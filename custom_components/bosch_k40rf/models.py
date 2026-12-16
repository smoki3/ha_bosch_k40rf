"""Data models and entity descriptions for Bosch Connect-Key K 40 RF (Buderus MX400)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re
from typing import Any, Callable

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntityDescription,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory

from .const import (
    CANDIDATE_DEVICES,
    CANDIDATE_DHW_CIRCUITS,
    CANDIDATE_HEAT_SOURCES,
    CANDIDATE_HEATING_CIRCUITS,
    CANDIDATE_SOLAR_CIRCUITS,
    CANDIDATE_VENTILATION_ZONES,
    CANDIDATE_ZONES,
    DEV_TYPE_DEVICE,
    DEV_TYPE_DHW_CIRCUIT,
    DEV_TYPE_GATEWAY,
    DEV_TYPE_HEAT_SOURCE,
    DEV_TYPE_HEATING_CIRCUIT,
    DEV_TYPE_POOL,
    DEV_TYPE_SOLAR_CIRCUIT,
    DEV_TYPE_VENTILATION,
    DEV_TYPE_ZONE,
    DOMAIN,
)


def get_via_device_kwargs(
    gateway_unique_id: str,
    gateway_device_id: str | None = None,
) -> dict[str, Any]:
    """Build parent device reference kwargs compatible with modern and older Home Assistant."""
    # Support via_device_id (HA 2026.8+); fall back to via_device on older versions
    annotations = getattr(DeviceInfo, "__annotations__", {})
    optional_keys = getattr(DeviceInfo, "__optional_keys__", frozenset())
    dataclass_fields = getattr(DeviceInfo, "__dataclass_fields__", {})
    if (
        "via_device_id" in annotations
        or "via_device_id" in optional_keys
        or "via_device_id" in dataclass_fields
        or hasattr(DeviceInfo, "via_device_id")
    ):
        if gateway_device_id:
            return {"via_device_id": gateway_device_id}
    return {"via_device": (DOMAIN, gateway_unique_id)}


_DEVICE_SUFFIX_RE = re.compile(
    r"\s+(?:"
    r"Heating circuit \d+|Heizkreis \d+"
    r"|DHW \d+|Warmwasser \d+"
    r"|Solar circuit \d+|Solarkreis \d+"
    r"|Hybrid\s*Manager"
    r"|HS[12]|hs[12]"
    r"|Ventilation\s+\w+"
    r"|Lüftung\s+\w+"
    r"|Zone \d+"
    r"|Device \d+|Gerät \d+"
    r"|Connect-Key(?:\s*K\s*40(?:\s*RF)?)?|MX\s*400"
    r")$",
    re.IGNORECASE,
)

_DEVICE_PREFIX_RE = re.compile(
    r"^(?:"
    r"Heating circuit \d+|Heizkreis \d+"
    r"|DHW \d+|Warmwasser \d+"
    r"|Solar circuit \d+|Solarkreis \d+"
    r"|Hybrid\s*Manager"
    r"|HS[12]|hs[12]"
    r"|Ventilation\s+\w+"
    r"|Lüftung\s+\w+"
    r"|Zone \d+"
    r"|Device \d+|Gerät \d+"
    r"|Connect-Key(?:\s*K\s*40(?:\s*RF)?)?|MX\s*400"
    r")\s+",
    re.IGNORECASE,
)


def clean_entity_name(name: str | None) -> str | None:
    """Strip redundant device names from entity names so Home Assistant does not duplicate them."""
    if not name:
        return name

    result = name
    changed = True
    while changed:
        changed = False
        new_result = _DEVICE_SUFFIX_RE.sub("", result)
        if new_result != result and new_result.strip():
            result = new_result.strip()
            changed = True
        new_result = _DEVICE_PREFIX_RE.sub("", result)
        if new_result != result and new_result.strip():
            result = new_result.strip()
            changed = True

    if not result:
        return name
    return result[0].upper() + result[1:]


def clean_non_hybrid_entity_name(name: str | None) -> str | None:
    """Strip boiler and hybrid manager references from entity names on non-hybrid systems."""
    if not name:
        return name

    prefixes = (
        "Boiler ",
        "boiler ",
        "Kessel ",
        "kessel ",
        "HybridManager ",
        "hybridmanager ",
        "HS1 ",
        "hs1 ",
    )
    suffixes = (
        " Boiler",
        " boiler",
        " Kessel",
        " kessel",
        " HybridManager",
        " hybridmanager",
        " HS1",
        " hs1",
    )
    infixes = (
        " Boiler ",
        " boiler ",
        " Kessel ",
        " kessel ",
        " HybridManager ",
        " hybridmanager ",
        " HS1 ",
        " hs1 ",
    )

    result = name
    changed = True
    while changed:
        changed = False
        for p in prefixes:
            if result.startswith(p):
                result = result[len(p):].lstrip()
                changed = True
        for s in suffixes:
            if result.endswith(s):
                result = result[:-len(s)].rstrip()
                changed = True

    for inf in infixes:
        while inf in result:
            result = result.replace(inf, " ")

    cleaned = result.strip()
    if not cleaned:
        return name
    return cleaned[0].upper() + cleaned[1:]


def decode_bosch_name(raw_val: Any) -> str | None:
    """Decode Bosch base64 utf-16be encoded string or return clean string."""
    if raw_val is None:
        return None
    val_str = str(raw_val).strip()
    if not val_str:
        return None
    try:
        decoded_bytes = base64.b64decode(val_str, validate=True)
        decoded = decoded_bytes.decode("utf-16be").strip("\x00 \t\n\r")
        if decoded:
            return decoded
    except Exception:
        pass
    return val_str


def sanitize_serial_number(raw_val: Any) -> str | None:
    """Validate and clean serial number string.

    Strips trailing padding/replacement characters (e.g. 0xFF -> \ufffd) and
    rejects corrupted binary memory dumps or strings containing control characters.
    """
    if raw_val is None:
        return None
    if isinstance(raw_val, float):
        try:
            val_str = str(int(raw_val))
        except (ValueError, OverflowError):
            val_str = str(raw_val).strip()
    else:
        val_str = str(raw_val).strip()

    if not val_str or val_str.lower() in ("none", "null", "unknown", "unavailable", "0"):
        return None

    # Strip trailing nulls, unicode replacement characters (\ufffd), or 0xFF padding
    val_clean = val_str.rstrip("\x00\ufffd \t\r\n\x1a\xff")

    # If any control characters (0..31, 127) or replacement characters remain, reject corrupted data
    if any(ord(c) < 32 or ord(c) == 127 or c == "\ufffd" for c in val_clean):
        return None

    # Bosch/Buderus serial numbers are 6..40 alphanumeric chars (plus optional hyphens or periods)
    if not re.fullmatch(r"[A-Za-z0-9\-\.]{6,40}", val_clean):
        return None

    # Must contain at least 5 digits
    if sum(1 for c in val_clean if c.isdigit()) < 5:
        return None

    return val_clean


def parse_notifications(raw_val: Any) -> str | int:
    """Parse notifications list or count."""
    if not raw_val:
        return "None"
    if isinstance(raw_val, list):
        if len(raw_val) == 0:
            return "None"
        if len(raw_val) == 1 and isinstance(raw_val[0], dict):
            dcd = raw_val[0].get("dcd", "")
            ccd = raw_val[0].get("ccd", "")
            return f"{dcd} ({ccd})"
        return f"{len(raw_val)} active"
    return str(raw_val)


def parse_appliance_name(raw_val: Any) -> str | None:
    """Extract primary appliance product name from basicInfo."""
    modules = raw_val.get("values") if isinstance(raw_val, dict) else raw_val
    if isinstance(modules, list):
        for m in modules:
            if isinstance(m, dict) and m.get("ProductName"):
                return m["ProductName"]
    return None


def parse_update_status(raw_val: Any) -> str | None:
    """Extract clean status string from complex update status object."""
    if isinstance(raw_val, dict):
        status = raw_val.get("status")
        if isinstance(status, dict):
            return status.get("value")
        if status:
            return str(status)
    return str(raw_val) if raw_val is not None else None


def parse_device_errors(raw_val: Any) -> str | None:
    """Extract clean error string from device errors list."""
    if isinstance(raw_val, dict):
        values = raw_val.get("values")
        if isinstance(values, list):
            active_errors = []
            for item in values:
                if isinstance(item, dict):
                    err_type = item.get("errorType", "")
                    val = item.get("value", "")
                    if val and val not in ("inactive", "noError", "valveTight"):
                        active_errors.append(f"{err_type}: {val}")
            if active_errors:
                return ", ".join(active_errors)[:255]
            return "No errors"
        return "No errors"
    elif isinstance(raw_val, list):
        if len(raw_val) == 0:
            return "No errors"
        return f"{len(raw_val)} errors"
    return str(raw_val) if raw_val is not None else None


def parse_smart_grid_mode(raw_val: Any) -> str | None:
    """Format Smart Grid Mode (0..3) to human-readable description."""
    if raw_val is None:
        return None
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    modes = {
        0: "Mode 1 (Blocked)",
        1: "Mode 2 (Normal)",
        2: "Mode 3 (Preferred)",
        3: "Mode 4 (Forced)",
    }
    try:
        idx = int(raw_val)
        return modes.get(idx, f"Mode {idx}")
    except (ValueError, TypeError):
        val_str = str(raw_val).strip()
        for k, v in modes.items():
            if val_str.lower() in (str(k), v.lower()):
                return v
        return val_str


def parse_active_heat_source(raw_val: Any) -> str:
    """Format active heat source to a clean human-readable description."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if not raw_val:
        return "None (Standby)"
    val_str = str(raw_val).strip().lower()
    mapping = {
        "none": "None (Standby)",
        "heatpump_only": "Heat pump",
        "appliance_only": "Boiler",
        "boiler_only": "Boiler",
        "both": "Parallel operation (heat pump + boiler)",
        "parallel": "Parallel operation (heat pump + boiler)",
        "additionalheater_only": "Auxiliary heater",
        "heatpump_and_additionalheater": "Heat pump + auxiliary heater",
        "unknown": "Determining",
        "off": "Off",
    }
    return mapping.get(val_str, str(raw_val).replace("_", " ").title())


def parse_compressor_timer(raw_val: Any) -> int | float:
    """Format compressor timer (minutes), defaulting to 0 when inactive."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if raw_val is None:
        return 0
    try:
        f_val = float(raw_val)
        return int(f_val) if f_val.is_integer() else f_val
    except (ValueError, TypeError):
        return 0


def parse_dhw_overall_status(raw_val: Any) -> str:
    """Format DHW overall status to a clean human-readable description."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if not raw_val:
        return "Unknown"
    val_str = str(raw_val).strip().lower()
    mapping = {
        "dhw_enabled": "DHW enabled",
        "dhw_disabled": "DHW disabled",
        "floor_drying": "Screed drying",
        "td": "Thermal disinfection",
        "extra": "Extra charge (Boost)",
        "away": "Away",
        "holiday": "Holiday",
        "manual_on_high": "Manual (High)",
        "manual_on_low": "Manual (Low)",
        "manual_on_eco": "Manual (Eco)",
        "manual_off": "Manual off",
        "auto": "Auto",
    }
    return mapping.get(val_str, str(raw_val).replace("_", " ").title())


def parse_hc_overall_status(raw_val: Any) -> str:
    """Format heating circuit overall status to a clean human-readable description."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if not raw_val:
        return "Unknown"
    val_str = str(raw_val).strip().lower()
    mapping = {
        "ch_enabled": "Heating enabled",
        "ch_disabled": "Heating disabled",
        "emergency_mode": "Emergency mode",
        "floor_drying": "Screed drying",
        "summer_idle": "Summer mode (Idle)",
        "boost": "Boost heating",
        "away": "Away",
        "holiday": "Holiday",
        "cooling_manual_on": "Cooling manual on",
        "cooling_manual_off": "Cooling manual off",
        "heating_manual_on": "Heating manual on",
        "heating_manual_off": "Heating manual off",
        "heating_auto": "Heating auto",
    }
    return mapping.get(val_str, str(raw_val).replace("_", " ").title())


def parse_su_wi_mode(raw_val: Any) -> str:
    """Format summer/winter mode to a clean description."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if not raw_val:
        return "Unknown"
    val_str = str(raw_val).strip().lower()
    mapping = {
        "forced": "Winter",
        "off": "Summer",
        "auto": "Auto",
        "automatic": "Auto",
        "cooling": "Cooling",
    }
    return mapping.get(val_str, str(raw_val).title())


def parse_holiday_mode(raw_val: Any) -> str:
    """Format holiday mode (0=off, 1=holiday at home, 2=holiday away)."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if raw_val is None:
        return "Off"
    try:
        val = int(raw_val)
    except (ValueError, TypeError):
        return str(raw_val)
    mapping = {
        0: "Off",
        1: "Holiday at home",
        2: "Holiday away",
    }
    return mapping.get(val, f"Mode {val}")


def parse_working_time(raw_val: Any) -> float | int | None:
    """Convert working time in seconds from gateway to hours."""
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("value", raw_val)
    if raw_val is None:
        return None
    try:
        val_sec = float(raw_val)
        val_hours = val_sec / 3600.0
        return int(val_hours) if val_hours.is_integer() else round(val_hours, 1)
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True, kw_only=True)
class BoschK40SensorEntityDescription(SensorEntityDescription):
    """Class describing Bosch K40 sensor entity."""

    resource_id: str
    target_device_type: str
    device_sub_id: str | None = None
    device_name: str | None = None
    value_key: str | None = None
    value_fn: Callable[[Any], Any] | None = None
    coordinator_fn: Callable[[Any], Any] | None = None


def parse_installation_date(coordinator: Any) -> date | None:
    """Parse combined installation date from SC day, month, year signals."""
    day_val = coordinator.get_value("/signals/SC.InstallationDate.Day")
    month_val = coordinator.get_value("/signals/SC.InstallationDate.Month")
    year_val = coordinator.get_value("/signals/SC.InstallationDate.Year")
    if day_val is None or month_val is None or year_val is None:
        return None
    try:
        day = int(day_val)
        month = int(month_val)
        year = int(year_val)
        if year < 100:
            year += 2000
        return date(year, month, day)
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True, kw_only=True)
class BoschK40BinarySensorEntityDescription(BinarySensorEntityDescription):
    """Class describing Bosch K40 binary sensor entity."""

    resource_id: str
    target_device_type: str
    device_sub_id: str | None = None
    device_name: str | None = None
    on_values: tuple[Any, ...] = (
        "on",
        "active",
        "yes",
        "ONLINE",
        "PAIRED",
        "SUPPORTED",
        "SUCCESS",
        "ch_enabled",
        "dhw_enabled",
        1,
        True,
    )


# ---------------------------------------------------------------------------
# SENSOR REGISTRY
# ---------------------------------------------------------------------------

def build_gateway_sensors() -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for the Parent Gateway device."""
    return [
        BoschK40SensorEntityDescription(
            key="gateway_brand",
            translation_key="gateway_brand",
            resource_id="/gateway/brand",
            name="Brand",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_firmware",
            translation_key="gateway_firmware",
            resource_id="/gateway/versionFirmware",
            name="Firmware version",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:cellphone-arrow-down",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_hardware",
            translation_key="gateway_hardware",
            resource_id="/gateway/versionHardware",
            name="Hardware version",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:chip",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_eth_mac",
            translation_key="gateway_eth_mac",
            resource_id="/gateway/eth/mac",
            name="Ethernet MAC address",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:ethernet",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_wifi_mac",
            translation_key="gateway_wifi_mac",
            resource_id="/gateway/wifi/mac",
            name="Wi-Fi MAC address",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:wifi",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_eth_ip",
            translation_key="gateway_eth_ip",
            resource_id="/gateway/eth/ip/ipv4",
            name="Ethernet IP address",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:ip-network",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_wifi_ip",
            translation_key="gateway_wifi_ip",
            resource_id="/gateway/wifi/ip/ipv4",
            name="Wi-Fi IP address",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:ip-network-outline",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_wifi_ssid",
            translation_key="gateway_wifi_ssid",
            resource_id="/gateway/wifi/ssid",
            name="Wi-Fi SSID",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:wifi-cog",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_data_processing",
            translation_key="gateway_data_processing",
            resource_id="/gateway/dataProcessing/status",
            name="Data processing status",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:cloud-sync",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_timezone",
            translation_key="gateway_timezone",
            resource_id="/gateway/tzInfo/timeZone",
            name="Timezone",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:map-clock",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_hotspot_remaining",
            translation_key="gateway_hotspot_remaining",
            resource_id="/gateway/wifi/hotspotRemainingTime",
            name="Hotspot remaining time",
            target_device_type=DEV_TYPE_GATEWAY,
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:timer-outline",
        ),
        BoschK40SensorEntityDescription(
            key="system_bus",
            translation_key="system_bus",
            resource_id="/system/bus",
            name="Bus system",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:cable-data",
        ),
        BoschK40SensorEntityDescription(
            key="system_type",
            translation_key="system_type",
            resource_id="/system/type",
            name="System type",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:cog",
        ),
        BoschK40SensorEntityDescription(
            key="system_notifications",
            translation_key="system_notifications",
            resource_id="/notifications",
            name="System notifications",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=parse_notifications,
            icon="mdi:alert-circle-outline",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_update_status",
            translation_key="gateway_update_status",
            resource_id="/gateway/update/status",
            name="Gateway update status",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=parse_update_status,
            icon="mdi:update",
        ),
        BoschK40SensorEntityDescription(
            key="system_update_status",
            translation_key="system_update_status",
            resource_id="/system/update/status",
            name="System update status",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=parse_update_status,
            icon="mdi:update",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_update_report",
            translation_key="gateway_update_report",
            resource_id="/gateway/update/report",
            name="Gateway update report",
            target_device_type=DEV_TYPE_GATEWAY,
            value_fn=parse_update_status,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:update",
        ),
        BoschK40SensorEntityDescription(
            key="gateway_wifi_pairing_status",
            translation_key="gateway_wifi_pairing_status",
            resource_id="/gateway/wifi/pairingStatus",
            name="Wi-Fi pairing status",
            target_device_type=DEV_TYPE_GATEWAY,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:wifi-settings",
        ),
    ]


def build_heat_source_global_sensors() -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for the central heat source / heat pump."""
    return [
        BoschK40SensorEntityDescription(
            key="sc_installation_date",
            translation_key="sc_installation_date",
            resource_id="/signals/SC.InstallationDate",
            name="Installation date",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id="hybman",
            device_name="HybridManager",
            device_class=SensorDeviceClass.DATE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:calendar-check",
            coordinator_fn=parse_installation_date,
        ),
        BoschK40SensorEntityDescription(
            key="smart_grid_mode",
            translation_key="smart_grid_mode",
            resource_id="/signals/HYBMAN.SmartGridMode",
            name="Smart grid mode",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id="hybman",
            device_name="HybridManager",
            icon="mdi:transmission-tower",
            value_fn=parse_smart_grid_mode,
        ),
        BoschK40SensorEntityDescription(
            key="hybman_time_till_next_compressor_start",
            translation_key="time_till_next_compressor_start",
            resource_id="/signals/HYBMAN.TimeTillNextCompressorStart",
            name="Time until compressor start",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id="hybman",
            device_name="HybridManager",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            icon="mdi:timer-sand",
            value_fn=parse_compressor_timer,
        ),
        BoschK40SensorEntityDescription(
            key="hybman_time_till_next_compressor_stop",
            translation_key="time_till_next_compressor_stop",
            resource_id="/signals/HYBMAN.TimeTillNextCompressorStop",
            name="Time until compressor stop",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id="hybman",
            device_name="HybridManager",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            icon="mdi:timer-sand-complete",
            value_fn=parse_compressor_timer,
        ),
        BoschK40SensorEntityDescription(
            key="outdoor_temperature",
            translation_key="outdoor_temperature",
            resource_id="/system/sensors/temperatures/outdoor_t1",
            name="Outdoor temperature",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key="actual_supply_temperature",
            translation_key="actual_supply_temperature",
            resource_id="/heatSources/actualSupplyTemperature",
            name="System supply temperature",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key="current_supply_setpoint",
            translation_key="current_supply_setpoint",
            resource_id="/heatSources/currentSupplySetpoint",
            name="System supply temperature (setpoint)",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-lines",
        ),
        BoschK40SensorEntityDescription(
            key="return_temperature",
            translation_key="return_temperature",
            resource_id="/heatSources/returnTemperature",
            name="Heat source return temperature",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key="system_pressure",
            translation_key="system_pressure",
            resource_id="/heatSources/systemPressure",
            name="System pressure",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.PRESSURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPressure.BAR,
            icon="mdi:gauge",
        ),
        BoschK40SensorEntityDescription(
            key="actual_modulation",
            translation_key="actual_modulation",
            resource_id="/heatSources/actualModulation",
            name="Modulation",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:speedometer",
        ),
        BoschK40SensorEntityDescription(
            key="actual_heat_demand",
            translation_key="actual_heat_demand",
            resource_id="/heatSources/actualHeatDemand",
            name="Heat demand",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:fire",
        ),
        BoschK40SensorEntityDescription(
            key="number_of_starts",
            translation_key="number_of_starts",
            resource_id="/heatSources/numberOfStarts",
            name="Total burner / compressor starts",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:counter",
        ),
        BoschK40SensorEntityDescription(
            key="refrigerant_circuits_online",
            translation_key="refrigerant_circuits_online",
            resource_id="/heatSources/numberOfRefrigerantCircuitsOnline",
            name="Refrigerant circuits online",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            state_class=SensorStateClass.MEASUREMENT,
            icon="mdi:numeric",
        ),
        BoschK40SensorEntityDescription(
            key="hybrid_active_heat_source",
            translation_key="active_heat_source",
            resource_id="/heatSources/hybrid/activeHeatSource",
            name="Active heat source",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id="hybman",
            device_name="HybridManager",
            icon="mdi:swap-horizontal-bold",
            value_fn=parse_active_heat_source,
        ),
        BoschK40SensorEntityDescription(
            key="evaporator_temp_tl1",
            translation_key="evaporator_temp_tl1",
            resource_id="/heatSources/sensors/evaporatorTemp_tl1",
            name="Evaporator temperature TL1",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:snowflake-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key="evaporator_temp_tl2",
            translation_key="evaporator_temp_tl2",
            resource_id="/heatSources/sensors/evaporatorTemp_tl2",
            name="Evaporator temperature TL2",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:snowflake-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key="cylinder_temperature",
            translation_key="cylinder_temperature",
            resource_id="/heatSources/dhw/cylinderTemperature",
            name="DHW storage temperature",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key="cylinder_upper_temp",
            translation_key="cylinder_upper_temp",
            resource_id="/heatSources/dhw/cylinderUpperTemp",
            name="DHW storage temperature top",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:water-boiler-outline",
        ),
        BoschK40SensorEntityDescription(
            key="additional_heater_flow_temp",
            translation_key="additional_heater_flow_temp",
            resource_id="/heatSources/additionalHeater/flowTemp",
            name="Auxiliary heater flow temperature",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-plus",
        ),
        BoschK40SensorEntityDescription(
            key="compressor_power_actual",
            translation_key="compressor_power_actual",
            resource_id="/heatSources/compressor/powerElecActual",
            name="Compressor electric power",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPower.WATT,
            icon="mdi:lightning-bolt",
        ),
        BoschK40SensorEntityDescription(
            key="eheater_power_actual",
            translation_key="eheater_power_actual",
            resource_id="/heatSources/eHeater/powerElecActual",
            name="Electric auxiliary heater power",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPower.WATT,
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="eheater_power_actual_low_res",
            translation_key="eheater_power_actual_low_res",
            resource_id="/heatSources/eHeater/powerElecActualLowResolution",
            name="Electric auxiliary heater power",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPower.KILO_WATT,
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="working_time_total_system",
            translation_key="working_time_total_system",
            resource_id="/heatSources/workingTime/totalSystem",
            name="Total system operating time",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.DURATION,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            suggested_display_precision=1,
            icon="mdi:clock-outline",
        ),
        # -------------------------------------------------------------------
        # ENERGY MONITORING (emon) - all sub-metrics fully broken down
        # -------------------------------------------------------------------
        # Total
        BoschK40SensorEntityDescription(
            key="emon_total_output",
            translation_key="emon_total_output",
            resource_id="/heatSources/emon/totalConsumption",
            name="Total heat energy produced",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:fire-circle",
        ),
        BoschK40SensorEntityDescription(
            key="emon_total_burner",
            translation_key="emon_total_burner",
            resource_id="/heatSources/emon/totalConsumption",
            name="Burner energy total",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="burner",
            icon="mdi:gas-burner",
        ),
        BoschK40SensorEntityDescription(
            key="emon_total_solar",
            translation_key="emon_total_solar",
            resource_id="/heatSources/emon/totalConsumption",
            name="Total solar yield",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="solar",
            icon="mdi:solar-power",
        ),
        BoschK40SensorEntityDescription(
            key="emon_total_electricity",
            translation_key="emon_total_electricity",
            resource_id="/heatSources/emon/totalConsumption",
            name="Total electricity consumption",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="electricity",
            icon="mdi:meter-electric",
        ),
        BoschK40SensorEntityDescription(
            key="emon_total_eheater",
            translation_key="emon_total_eheater",
            resource_id="/heatSources/emon/totalConsumption",
            name="Auxiliary heater energy total",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="eheater",
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="emon_total_compressor",
            translation_key="emon_total_compressor",
            resource_id="/heatSources/emon/totalConsumption",
            name="Compressor energy total",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:heat-pump",
        ),
        # Heating (ch)
        BoschK40SensorEntityDescription(
            key="emon_ch_output",
            translation_key="emon_ch_output",
            resource_id="/heatSources/emon/chConsumption",
            name="Heat energy produced heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key="emon_ch_burner",
            translation_key="emon_ch_burner",
            resource_id="/heatSources/emon/chConsumption",
            name="Burner energy heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="burner",
            icon="mdi:gas-burner",
        ),
        BoschK40SensorEntityDescription(
            key="emon_ch_electricity",
            translation_key="emon_ch_electricity",
            resource_id="/heatSources/emon/chConsumption",
            name="Electricity consumption heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="electricity",
            icon="mdi:meter-electric",
        ),
        BoschK40SensorEntityDescription(
            key="emon_ch_eheater",
            translation_key="emon_ch_eheater",
            resource_id="/heatSources/emon/chConsumption",
            name="Auxiliary heater energy heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="eheater",
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="emon_ch_compressor",
            translation_key="emon_ch_compressor",
            resource_id="/heatSources/emon/chConsumption",
            name="Compressor energy heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:heat-pump",
        ),
        # Domestic hot water (dhw)
        BoschK40SensorEntityDescription(
            key="emon_dhw_output",
            translation_key="emon_dhw_output",
            resource_id="/heatSources/emon/dhwConsumption",
            name="Heat energy produced DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key="emon_dhw_burner",
            translation_key="emon_dhw_burner",
            resource_id="/heatSources/emon/dhwConsumption",
            name="Burner energy DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="burner",
            icon="mdi:gas-burner",
        ),
        BoschK40SensorEntityDescription(
            key="emon_dhw_electricity",
            translation_key="emon_dhw_electricity",
            resource_id="/heatSources/emon/dhwConsumption",
            name="Electricity consumption DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="electricity",
            icon="mdi:meter-electric",
        ),
        BoschK40SensorEntityDescription(
            key="emon_dhw_eheater",
            translation_key="emon_dhw_eheater",
            resource_id="/heatSources/emon/dhwConsumption",
            name="Auxiliary heater energy DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="eheater",
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="emon_dhw_compressor",
            translation_key="emon_dhw_compressor",
            resource_id="/heatSources/emon/dhwConsumption",
            name="Compressor energy DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:heat-pump",
        ),
        # Cooling
        BoschK40SensorEntityDescription(
            key="emon_cooling_output",
            translation_key="emon_cooling_output",
            resource_id="/heatSources/emon/coolingConsumption",
            name="Cooling energy produced",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:snowflake",
        ),
        BoschK40SensorEntityDescription(
            key="emon_cooling_electricity",
            translation_key="emon_cooling_electricity",
            resource_id="/heatSources/emon/coolingConsumption",
            name="Electricity consumption cooling",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:meter-electric",
        ),
        # Pool
        BoschK40SensorEntityDescription(
            key="emon_pool_output",
            translation_key="emon_pool_output",
            resource_id="/heatSources/emon/poolConsumption",
            name="Heat energy produced pool",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:pool",
        ),
        # Variable tariff
        BoschK40SensorEntityDescription(
            key="tariff_ch_setpoint",
            translation_key="tariff_ch_setpoint",
            resource_id="/system/variableTariff/ch/currentSetpoint",
            name="Heating temperature setpoint tariff",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:cash-clock",
        ),
        BoschK40SensorEntityDescription(
            key="tariff_price_categorization",
            translation_key="tariff_price_categorization",
            resource_id="/system/variableTariff/currentPriceCatagorization",
            name="Electricity price level",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            state_class=SensorStateClass.MEASUREMENT,
            icon="mdi:tag-outline",
        ),
        BoschK40SensorEntityDescription(
            key="tariff_id",
            translation_key="tariff_id",
            resource_id="/system/variableTariff/tariffId",
            name="Active electricity tariff",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:identifier",
        ),
        BoschK40SensorEntityDescription(
            key="heat_sources_em_status",
            translation_key="heat_sources_em_status",
            resource_id="/heatSources/emStatus",
            name="Energy management status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:lightning-bolt",
        ),
        # Variable Tariff
        BoschK40SensorEntityDescription(
            key="variable_tariff_support_status",
            translation_key="variable_tariff_support_status",
            resource_id="/system/variableTariff/supportStatus",
            name="Variable electricity tariff support",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:currency-eur",
        ),
        BoschK40SensorEntityDescription(
            key="variable_tariff_ch_status",
            translation_key="variable_tariff_ch_status",
            resource_id="/system/variableTariff/ch/status",
            name="Variable tariff heating status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:tag-outline",
        ),
        BoschK40SensorEntityDescription(
            key="variable_tariff_dhw_status",
            translation_key="variable_tariff_dhw_status",
            resource_id="/system/variableTariff/dhw/status",
            name="Variable tariff DHW status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:tag-outline",
        ),
        BoschK40SensorEntityDescription(
            key="variable_tariff_dhw_current_opmode",
            translation_key="variable_tariff_dhw_current_opmode",
            resource_id="/system/variableTariff/dhw/currentOpmode",
            name="Variable tariff DHW operation mode",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:cog",
        ),
        BoschK40SensorEntityDescription(
            key="variable_tariff_ch_high_price_delta",
            translation_key="variable_tariff_ch_high_price_delta",
            resource_id="/system/variableTariff/ch/highPriceDelta",
            name="Variable tariff high price delta",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key="variable_tariff_ch_low_price_delta",
            translation_key="variable_tariff_ch_low_price_delta",
            resource_id="/system/variableTariff/ch/lowPriceDelta",
            name="Variable tariff low price delta",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key="variable_tariff_ch_mid_price_setpoint",
            translation_key="variable_tariff_ch_mid_price_setpoint",
            resource_id="/system/variableTariff/ch/midPriceSetpoint",
            name="Variable tariff normal price setpoint",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key="devices_inclusion_time",
            translation_key="devices_inclusion_time",
            resource_id="/devices/inclusionTime",
            name="Device pairing time remaining",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:timer-sand",
        ),
        BoschK40SensorEntityDescription(
            key="devices_rhc_assigned",
            translation_key="devices_rhc_assigned",
            resource_id="/devices/rhc/assignedTo",
            name="Room thermostat circuit assignment",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key="devices_uhc_assigned",
            translation_key="devices_uhc_assigned",
            resource_id="/devices/uhc/assignedTo",
            name="Underfloor heating circuit assignment",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key="zones_configuration_max",
            translation_key="zones_configuration_max",
            resource_id="/zones/configuration",
            name="Maximum supported zones",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=lambda x: x.get("values", {}).get("maxSupportedZones", [{}])[1].get("value") if isinstance(x, dict) and len(x.get("values", {}).get("maxSupportedZones", [])) > 1 else None,
            icon="mdi:home-group",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_additional_heater_ch",
            translation_key="pc_aff_additional_heater_ch",
            resource_id="/system/powerConstraints/affectedDomain/additionalHeaterCh",
            name="Power limit auxiliary heater heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_additional_heater_dhw_tank",
            translation_key="pc_aff_additional_heater_dhw_tank",
            resource_id="/system/powerConstraints/affectedDomain/additionalHeaterDhwTank",
            name="Power limit auxiliary heater DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_additional_heater_pri",
            translation_key="pc_aff_additional_heater_pri",
            resource_id="/system/powerConstraints/affectedDomain/additionalHeaterPrimaryCircuit",
            name="Power limit auxiliary heater primary",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_ch",
            translation_key="pc_aff_ch",
            resource_id="/system/powerConstraints/affectedDomain/ch",
            name="Power limit heating",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_cooling",
            translation_key="pc_aff_cooling",
            resource_id="/system/powerConstraints/affectedDomain/cooling",
            name="Power limit cooling",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:snowflake",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_dhw",
            translation_key="pc_aff_dhw",
            resource_id="/system/powerConstraints/affectedDomain/dhw",
            name="Power limit DHW",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_pool",
            translation_key="pc_aff_pool",
            resource_id="/system/powerConstraints/affectedDomain/pool",
            name="Power limit pool",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:pool",
        ),
        BoschK40SensorEntityDescription(
            key="pc_aff_refrigerant_circuit",
            translation_key="pc_aff_refrigerant_circuit",
            resource_id="/system/powerConstraints/affectedDomain/refrigerantCircuit",
            name="Power limit refrigerant circuit",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:heat-pump",
        ),
    ]


def build_heat_source_unit_sensors(hs_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for a specific heat source unit (hs1..hs6)."""
    sub_title = hs_id.upper()
    return [
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_heat_pump_type",
            translation_key="heat_pump_type",
            resource_id=f"/heatSources/{hs_id}/heatPumpType",
            name=f"Heat pump type {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            icon="mdi:heat-pump",
        ),
        # Starts breakdown (ch, dhw, total)
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_starts_total",
            translation_key="starts_total",
            resource_id=f"/heatSources/{hs_id}/numberOfStarts",
            name=f"Total starts {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            value_key="total",
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:counter",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_starts_ch",
            translation_key="starts_ch",
            resource_id=f"/heatSources/{hs_id}/numberOfStarts",
            name=f"Starts heating {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            value_key="ch",
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_starts_dhw",
            translation_key="starts_dhw",
            resource_id=f"/heatSources/{hs_id}/numberOfStarts",
            name=f"Starts DHW {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            value_key="dhw",
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:water-boiler",
        ),
        # Working time
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_working_time_total",
            translation_key="working_time_total",
            resource_id=f"/heatSources/{hs_id}/workingTime",
            name=f"Total operating time {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            value_key="total",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            suggested_display_precision=1,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:clock-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_working_time_ch",
            translation_key="working_time_ch",
            resource_id=f"/heatSources/{hs_id}/workingTime",
            name=f"Operating time heating {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            value_key="ch",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            suggested_display_precision=1,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_working_time_dhw",
            translation_key="working_time_dhw",
            resource_id=f"/heatSources/{hs_id}/workingTime",
            name=f"Operating time DHW {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            value_key="dhw",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            suggested_display_precision=1,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_odu_fan_speed",
            translation_key="odu_fan_speed",
            resource_id=f"/heatSources/{hs_id}/oduFanSpeed",
            name=f"Outdoor unit fan speed {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:fan",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_pump_volume_flow",
            translation_key="pump_volume_flow",
            resource_id=f"/heatSources/{hs_id}/pumpVolumeFlow",
            name=f"Pump flow rate {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_HOUR,
            icon="mdi:water-pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_return_flow_temp",
            translation_key="return_flow_temp",
            resource_id=f"/heatSources/{hs_id}/returnFlowTemp",
            name=f"Heat pump return temperature (internal) {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_supply_flow_condenser_temp",
            translation_key="supply_flow_condenser_temp",
            resource_id=f"/heatSources/{hs_id}/supplyFlowCondenserTemp",
            name=f"Condenser supply temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_compressor_actual_speed",
            translation_key="compressor_actual_speed",
            resource_id=f"/heatSources/{hs_id}/refrigerant/compressorActualSpeed",
            name=f"Compressor speed {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:speedometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_compressor_power_actual",
            translation_key="compressor_power_actual",
            resource_id=f"/heatSources/{hs_id}/refrigerant/compressorElecPowerActual",
            name=f"Compressor power {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPower.WATT,
            icon="mdi:lightning-bolt",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_compressor_temp",
            translation_key="compressor_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/compressorTemp",
            name=f"Compressor temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_heat_carrier_pump_speed",
            translation_key="heat_carrier_pump_speed",
            resource_id=f"/heatSources/{hs_id}/refrigerant/heatCarrierPumpSpeed",
            name=f"Heat carrier pump speed {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_high_pressure_temp",
            translation_key="high_pressure_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/highPressureTemp",
            name=f"High pressure temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-high",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_hot_gas_temp",
            translation_key="hot_gas_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/hotGasTemp",
            name=f"Hot gas temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:fire-alert",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_liquid_pipe_cooling_temp",
            translation_key="liquid_pipe_cooling_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/liquidPipeCoolingTemp",
            name=f"Liquid pipe cooling temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-snowflake",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_liquid_pipe_heating_temp",
            translation_key="liquid_pipe_heating_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/liquidPipeHeatingTemp",
            name=f"Liquid pipe heating temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_low_pressure_temp",
            translation_key="low_pressure_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/lowPressureTemp",
            name=f"Low pressure temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-low",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_refrigerant_status",
            translation_key="refrigerant_status",
            resource_id=f"/heatSources/{hs_id}/refrigerant/status",
            name=f"Refrigerant circuit status {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            icon="mdi:information-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_suction_gas_temp",
            translation_key="suction_gas_temp",
            resource_id=f"/heatSources/{hs_id}/refrigerant/suctionGasTemp",
            name=f"Suction gas temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_safety_board_status",
            translation_key="safety_board_status",
            resource_id=f"/heatSources/{hs_id}/safetyBoard/status",
            name=f"Safety board status {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            icon="mdi:shield-check-outline",
        ),
        # Brine circuit (ground source)
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_brine_collector_inflow",
            translation_key="brine_collector_inflow",
            resource_id=f"/heatSources/{hs_id}/brineCircuit/collectorInflowTemp",
            name=f"Brine circuit inflow temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_brine_collector_outflow",
            translation_key="brine_collector_outflow",
            resource_id=f"/heatSources/{hs_id}/brineCircuit/collectorOutflowTemp",
            name=f"Brine circuit outflow temperature {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_brine_pressure",
            translation_key="brine_pressure",
            resource_id=f"/heatSources/{hs_id}/brineCircuit/pressure",
            name=f"Brine pressure {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.PRESSURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPressure.BAR,
            icon="mdi:gauge",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_brine_pump_speed",
            translation_key="brine_pump_speed",
            resource_id=f"/heatSources/{hs_id}/brineCircuit/pumpSpeed",
            name=f"Brine pump speed {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_brine_volume_flow",
            translation_key="brine_volume_flow",
            resource_id=f"/heatSources/{hs_id}/brineCircuit/volumeFlow",
            name=f"Brine flow rate {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_HOUR,
            icon="mdi:water-pump",
        ),
        # Unit-specific emon sensors
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_total_output",
            translation_key="emon_total_output",
            resource_id=f"/heatSources/{hs_id}/emon/totalConsumption",
            name=f"Total heat energy produced {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:fire-circle",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_total_compressor",
            translation_key="emon_total_compressor",
            resource_id=f"/heatSources/{hs_id}/emon/totalConsumption",
            name=f"Compressor energy total {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:heat-pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_total_eheater",
            translation_key="emon_total_eheater",
            resource_id=f"/heatSources/{hs_id}/emon/totalConsumption",
            name=f"Auxiliary heater energy total {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="eheater",
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_ch_output",
            translation_key="emon_ch_output",
            resource_id=f"/heatSources/{hs_id}/emon/chConsumption",
            name=f"Heat energy produced heating {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_ch_compressor",
            translation_key="emon_ch_compressor",
            resource_id=f"/heatSources/{hs_id}/emon/chConsumption",
            name=f"Compressor energy heating {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:heat-pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_ch_eheater",
            translation_key="emon_ch_eheater",
            resource_id=f"/heatSources/{hs_id}/emon/chConsumption",
            name=f"Auxiliary heater energy heating {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="eheater",
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_dhw_output",
            translation_key="emon_dhw_output",
            resource_id=f"/heatSources/{hs_id}/emon/dhwConsumption",
            name=f"Heat energy produced DHW {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="outputProduced",
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_dhw_compressor",
            translation_key="emon_dhw_compressor",
            resource_id=f"/heatSources/{hs_id}/emon/dhwConsumption",
            name=f"Compressor energy DHW {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="compressor",
            icon="mdi:heat-pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hs_id}_emon_dhw_eheater",
            translation_key="emon_dhw_eheater",
            resource_id=f"/heatSources/{hs_id}/emon/dhwConsumption",
            name=f"Auxiliary heater energy DHW {sub_title}",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_sub_id=hs_id,
            device_name=f"Heat source {sub_title}",
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            value_key="eheater",
            icon="mdi:heating-coil",
        ),
    ]


def build_heating_circuit_sensors(hc_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for heating circuit (hc1..hc4)."""
    num = hc_id.replace("hc", "")
    dev_name = f"Heating circuit {num}"
    return [
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_room_temperature",
            translation_key="room_temperature",
            resource_id=f"/heatingCircuits/{hc_id}/roomtemperature",
            name="Room temperature",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:home-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_current_room_setpoint",
            translation_key="room_temperature_setpoint",
            resource_id=f"/heatingCircuits/{hc_id}/currentRoomSetpoint",
            name="Room temperature setpoint",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:home-thermometer-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_actual_humidity",
            translation_key="actual_humidity",
            resource_id=f"/heatingCircuits/{hc_id}/actualHumidity",
            name="Humidity",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:water-percent",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_max_flow_temp",
            translation_key="max_flow_temp",
            resource_id=f"/heatingCircuits/{hc_id}/maxFlowTemp",
            name="Max heating circuit flow temperature",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-high",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_mixer_position",
            translation_key="mixer_position",
            resource_id=f"/heatingCircuits/{hc_id}/mixerPosition",
            name="Mixer position",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:valve",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_current_su_wi_mode",
            translation_key="current_su_wi_mode",
            resource_id=f"/heatingCircuits/{hc_id}/currentSuWiMode",
            name="Summer/winter mode",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            icon="mdi:weather-sunny-alert",
            value_fn=parse_su_wi_mode,
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_overall_status",
            translation_key="overall_status",
            resource_id=f"/heatingCircuits/{hc_id}/overallStatus",
            name="Status",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            icon="mdi:radiator",
            value_fn=parse_hc_overall_status,
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_boost_remaining_time",
            translation_key="boost_remaining_time",
            resource_id=f"/heatingCircuits/{hc_id}/boostRemainingTime",
            name="Boost remaining time",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            icon="mdi:timer-sand",
        ),
        BoschK40SensorEntityDescription(
            key=f"{hc_id}_holiday_mode",
            translation_key="holiday_mode",
            resource_id=f"/signals/SC.{hc_id.upper()}.HolidayMode",
            name="Holiday mode",
            target_device_type=DEV_TYPE_HEATING_CIRCUIT,
            device_sub_id=hc_id,
            device_name=dev_name,
            icon="mdi:bag-suitcase",
            value_fn=parse_holiday_mode,
        ),
    ]


def build_dhw_circuit_sensors(dhw_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for DHW circuit (dhw1..dhw2)."""
    num = dhw_id.replace("dhw", "")
    dev_name = f"DHW {num}"
    return [
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_actual_temp",
            translation_key="dhw_temperature",
            resource_id=f"/dhwCircuits/{dhw_id}/actualTemp",
            name="DHW temperature",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:water-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_current_setpoint",
            translation_key="target_dhw_temperature",
            resource_id=f"/dhwCircuits/{dhw_id}/currentSetpoint",
            name="Target DHW temperature",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-lines",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_out_temp",
            translation_key="out_temperature",
            resource_id=f"/dhwCircuits/{dhw_id}/outTemp",
            name="Outlet temperature",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_current_friwa_supply_temp",
            translation_key="friwa_supply_temp",
            resource_id=f"/dhwCircuits/{dhw_id}/currentFriwaSupplyTemperature",
            name="Fresh water supply temperature",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:water-boiler",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_friwa_primary_pump_modulation",
            translation_key="friwa_primary_pump_modulation",
            resource_id=f"/dhwCircuits/{dhw_id}/friwaPrimaryPumpModulation",
            name="Fresh water primary pump modulation",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_volume_flow",
            translation_key="volume_flow",
            resource_id=f"/dhwCircuits/{dhw_id}/volumeFlow",
            name="Flow rate",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
            icon="mdi:waves",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_current_temperature_level",
            translation_key="temperature_level",
            resource_id=f"/dhwCircuits/{dhw_id}/currentTemperatureLevel",
            name="Temperature level",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            icon="mdi:thermometer-alert",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_overall_status",
            translation_key="overall_status",
            resource_id=f"/dhwCircuits/{dhw_id}/overallStatus",
            name="Status",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            icon="mdi:water-boiler",
            value_fn=parse_dhw_overall_status,
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_charge_remaining_time",
            translation_key="charge_remaining_time",
            resource_id=f"/dhwCircuits/{dhw_id}/chargeRemainingTime",
            name="Charge remaining time",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            icon="mdi:timer-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dhw_id}_holiday_mode",
            translation_key="holiday_mode",
            resource_id=f"/signals/SC.{dhw_id.upper()}.HolidayMode",
            name="Holiday mode",
            target_device_type=DEV_TYPE_DHW_CIRCUIT,
            device_sub_id=dhw_id,
            device_name=dev_name,
            icon="mdi:bag-suitcase",
            value_fn=parse_holiday_mode,
        ),
    ]


def build_solar_circuit_sensors(sc_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for solar circuits (sc1)."""
    num = sc_id.replace("sc", "")
    dev_name = f"Solar circuit {num}"
    return [
        BoschK40SensorEntityDescription(
            key=f"{sc_id}_collector_temp",
            translation_key="solar_collector_temperature",
            resource_id=f"/solarCircuits/{sc_id}/collectorTemperature",
            name="Solar collector temperature",
            target_device_type=DEV_TYPE_SOLAR_CIRCUIT,
            device_sub_id=sc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:solar-power",
        ),
        BoschK40SensorEntityDescription(
            key=f"{sc_id}_dhw_tank_bottom_temp",
            translation_key="solar_storage_temperature",
            resource_id=f"/solarCircuits/{sc_id}/dhwTankBottomTemperature",
            name="Solar storage temperature",
            target_device_type=DEV_TYPE_SOLAR_CIRCUIT,
            device_sub_id=sc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key=f"{sc_id}_pump_modulation",
            translation_key="solar_pump_modulation",
            resource_id=f"/solarCircuits/{sc_id}/pumpModulation",
            name="Solar pump modulation",
            target_device_type=DEV_TYPE_SOLAR_CIRCUIT,
            device_sub_id=sc_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:pump",
        ),
        BoschK40SensorEntityDescription(
            key=f"{sc_id}_solar_yield",
            translation_key="solar_yield",
            resource_id=f"/solarCircuits/{sc_id}/solarYield",
            name="Solar yield",
            target_device_type=DEV_TYPE_SOLAR_CIRCUIT,
            device_sub_id=sc_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
            icon="mdi:solar-power-variant",
        ),
    ]


def build_ventilation_sensors(vz_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for ventilation (zone1)."""
    dev_name = f"Ventilation {vz_id}"
    return [
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_outdoor_temp",
            translation_key="outdoor_temperature",
            resource_id=f"/ventilation/{vz_id}/sensors/outdoorTemp",
            name="Outdoor temperature",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_supply_temp",
            translation_key="supply_air_temp",
            resource_id=f"/ventilation/{vz_id}/sensors/supplyTemp",
            name="Supply air temperature",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_extract_temp",
            translation_key="extract_air_temp",
            resource_id=f"/ventilation/{vz_id}/sensors/extractTemp",
            name="Extract air temperature",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-down",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_exhaust_temp",
            translation_key="exhaust_air_temp",
            resource_id=f"/ventilation/{vz_id}/sensors/exhaustTemp",
            name="Exhaust air temperature",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-minus",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_internal_humidity",
            translation_key="internal_humidity",
            resource_id=f"/ventilation/{vz_id}/sensors/internalHumidity",
            name="Indoor humidity",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:water-percent",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_external_humidity",
            translation_key="external_humidity",
            resource_id=f"/ventilation/{vz_id}/sensors/externalHumidity",
            name="Outdoor humidity",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:water-percent",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_internal_air_quality",
            translation_key="internal_air_quality",
            resource_id=f"/ventilation/{vz_id}/sensors/internalAirQuality",
            name="Indoor air quality",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.AQI,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement="ppm",
            icon="mdi:air-filter",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_external_air_quality",
            translation_key="external_air_quality",
            resource_id=f"/ventilation/{vz_id}/sensors/externalAirQuality",
            name="Outdoor air quality",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.AQI,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement="ppm",
            icon="mdi:air-filter",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_supply_fan_speed",
            translation_key="supply_fan_speed",
            resource_id=f"/ventilation/{vz_id}/sensors/supplyFanRotation",
            name="Supply fan speed",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement="rpm",
            icon="mdi:fan",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_exhaust_fan_speed",
            translation_key="exhaust_fan_speed",
            resource_id=f"/ventilation/{vz_id}/exhaustFanSpeed",
            name="Exhaust fan speed",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement="rpm",
            icon="mdi:fan",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_supply_fan_power",
            translation_key="supply_fan_power",
            resource_id=f"/ventilation/{vz_id}/supplyFanPower",
            name="Supply fan power",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:fan",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_exhaust_fan_power",
            translation_key="exhaust_fan_power",
            resource_id=f"/ventilation/{vz_id}/exhaustFanPower",
            name="Exhaust fan power",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:fan",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_exhaust_fan_level",
            translation_key="exhaust_fan_level",
            resource_id=f"/ventilation/{vz_id}/exhaustFanLevel",
            name="Fan level",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            icon="mdi:fan-speed-1",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_filter_remaining_time",
            translation_key="filter_remaining_time",
            resource_id=f"/ventilation/{vz_id}/filter/remainingTime",
            name="Filter remaining time",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            icon="mdi:air-filter",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_appliance_run_time",
            translation_key="appliance_run_time",
            resource_id=f"/ventilation/{vz_id}/applianceRunTime",
            name="Operating time",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.DURATION,
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfTime.MINUTES,
            icon="mdi:clock-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_el_aux_heater_power",
            translation_key="el_aux_heater_power",
            resource_id=f"/ventilation/{vz_id}/elAuxHeaterPower",
            name="Auxiliary heater power",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_electrical_aux_heater_power",
            translation_key="electrical_aux_heater_power",
            resource_id=f"/ventilation/{vz_id}/electricalAuxHeaterPower",
            name="Electric auxiliary heater power",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:heating-coil",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_max_indoor_air_quality",
            translation_key="max_indoor_air_quality",
            resource_id=f"/ventilation/{vz_id}/maxIndoorAirQuality",
            name="Max indoor air quality limit",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.AQI,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement="ppm",
            entity_category=EntityCategory.CONFIG,
            icon="mdi:air-filter",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_max_relative_humidity",
            translation_key="max_relative_humidity",
            resource_id=f"/ventilation/{vz_id}/maxRelativeHumidity",
            name="Max relative humidity limit",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.CONFIG,
            icon="mdi:water-percent",
        ),
        BoschK40SensorEntityDescription(
            key=f"{vz_id}_summer_bypass_flap_power",
            translation_key="summer_bypass_flap_power",
            resource_id=f"/ventilation/{vz_id}/summerBypass/flapPower",
            name="Summer bypass damper position",
            target_device_type=DEV_TYPE_VENTILATION,
            device_sub_id=vz_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:valve",
        ),
    ]


def build_pool_sensor() -> BoschK40SensorEntityDescription:
    """Build sensor description for pool."""
    return BoschK40SensorEntityDescription(
        key="pool_current_temperature",
        translation_key="pool_temperature",
        resource_id="/pool/currentTemp",
        name="Pool temperature",
        target_device_type=DEV_TYPE_POOL,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        icon="mdi:pool",
    )


def build_zone_sensors(zone_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for heating zone (zone1..zone16)."""
    num = zone_id.replace("zone", "")
    dev_name = f"Zone {num}"
    return [
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_average_current_temp",
            translation_key="room_temperature",
            resource_id=f"/zones/{zone_id}/averageCurrentTemperature",
            name="Room temperature",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:home-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_average_actual_humidity",
            translation_key="actual_humidity",
            resource_id=f"/zones/{zone_id}/averageActualHumidity",
            name="Humidity",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:water-percent",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_current_room_setpoint",
            translation_key="room_temperature_setpoint",
            resource_id=f"/zones/{zone_id}/currentRoomSetpoint",
            name="Room temperature setpoint",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:home-thermometer-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_heating_operation_mode",
            translation_key="heating_mode",
            resource_id=f"/zones/{zone_id}/heating/operationMode",
            name="Heating mode",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_cooling_operation_mode",
            translation_key="cooling_mode",
            resource_id=f"/zones/{zone_id}/cooling/operationMode",
            name="Cooling mode",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            icon="mdi:snowflake",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_name",
            translation_key="zone_name",
            resource_id=f"/zones/{zone_id}/name",
            name="Zone name",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            value_fn=decode_bosch_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:tag-text-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_heating_manual_setpoint",
            translation_key="manual_heating_setpoint",
            resource_id=f"/zones/{zone_id}/heating/manualRoomSetpoint",
            name="Manual heating setpoint",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_heating_temp_setpoint",
            translation_key="temporary_heating_setpoint",
            resource_id=f"/zones/{zone_id}/heating/temporaryRoomSetpoint",
            name="Temporary heating setpoint",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-chevron-up",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_cooling_manual_setpoint",
            translation_key="manual_cooling_setpoint",
            resource_id=f"/zones/{zone_id}/cooling/manualRoomSetpoint",
            name="Manual cooling setpoint",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:snowflake-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_cooling_temp_setpoint",
            translation_key="temporary_cooling_setpoint",
            resource_id=f"/zones/{zone_id}/cooling/temporaryRoomSetpoint",
            name="Temporary cooling setpoint",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:snowflake-thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{zone_id}_icon",
            translation_key="zone_icon",
            resource_id=f"/zones/{zone_id}/icon",
            name="Zone icon",
            target_device_type=DEV_TYPE_ZONE,
            device_sub_id=zone_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:home-variant-outline",
        ),
    ]


def build_rf_device_sensors(dev_id: str) -> list[BoschK40SensorEntityDescription]:
    """Build sensor descriptions for RF paired device (device1..device32)."""
    num = dev_id.replace("device", "")
    dev_name = f"Device {num}"
    return [
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_room_temperature",
            translation_key="room_temperature",
            resource_id=f"/devices/{dev_id}/roomtemperature",
            name="Room temperature",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_current_room_setpoint",
            translation_key="room_temperature_setpoint",
            resource_id=f"/devices/{dev_id}/currentRoomSetpoint",
            name="Room temperature setpoint",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            icon="mdi:thermometer-lines",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_actual_humidity",
            translation_key="actual_humidity",
            resource_id=f"/devices/{dev_id}/actualHumidity",
            name="Humidity",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:water-percent",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_actuator_modulation",
            translation_key="actuator_modulation",
            resource_id=f"/devices/{dev_id}/actuatorModulation",
            name="Actuator modulation",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:valve",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_battery",
            translation_key="battery",
            resource_id=f"/devices/{dev_id}/battery",
            name="Battery",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            icon="mdi:battery",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_signal",
            translation_key="signal_strength",
            resource_id=f"/devices/{dev_id}/signal",
            name="Signal strength",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:wifi-strength-2",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_signal_icon",
            translation_key="signal_rating",
            resource_id=f"/devices/{dev_id}/signalIcon",
            name="Signal rating",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:signal-variant",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_name",
            translation_key="device_model",
            resource_id=f"/devices/{dev_id}/name",
            name="Model",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:cellphone-link",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_type",
            translation_key="device_type",
            resource_id=f"/devices/{dev_id}/type",
            name="Device type",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:shape",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_firmware",
            translation_key="device_firmware",
            resource_id=f"/devices/{dev_id}/versionFirmware",
            name="Firmware",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:chip",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_assigned_hc",
            translation_key="assigned_heating_circuit",
            resource_id=f"/devices/{dev_id}/assignedHC",
            name="Assigned heating circuit",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:radiator",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_actuator_power",
            translation_key="actuator_power",
            resource_id=f"/devices/{dev_id}/actuatorPower",
            name="Actuator power",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            icon="mdi:power",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_operation_mode",
            translation_key="operation_mode",
            resource_id=f"/devices/{dev_id}/operationMode",
            name="Operation mode",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            icon="mdi:cog",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_rf_error_cause",
            translation_key="rf_error_cause",
            resource_id=f"/devices/{dev_id}/rfErrorCause",
            name="RF error cause",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:alert-circle-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_rf_time_connection_lost",
            translation_key="rf_connection_lost_time",
            resource_id=f"/devices/{dev_id}/rfTimeofConnectionLost",
            name="Connection lost timestamp",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:clock-alert-outline",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_sgtin",
            translation_key="sgtin",
            resource_id=f"/devices/{dev_id}/sgtin",
            name="Serial number (SGTIN)",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:barcode",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_zone_id",
            translation_key="assigned_zone",
            resource_id=f"/devices/{dev_id}/zoneId",
            name="Assigned zone",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            icon="mdi:home-group",
        ),
        BoschK40SensorEntityDescription(
            key=f"{dev_id}_errors",
            translation_key="device_errors",
            resource_id=f"/devices/{dev_id}/errors",
            name="Device errors",
            target_device_type=DEV_TYPE_DEVICE,
            device_sub_id=dev_id,
            device_name=dev_name,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=parse_device_errors,
            icon="mdi:alert-circle",
        ),
    ]


# ---------------------------------------------------------------------------
# BINARY SENSOR REGISTRY
# ---------------------------------------------------------------------------

def build_binary_sensors() -> list[BoschK40BinarySensorEntityDescription]:
    """Build all known binary sensor descriptions."""
    descriptions: list[BoschK40BinarySensorEntityDescription] = [
        # Heat source / boiler
        BoschK40BinarySensorEntityDescription(
            key="flame_status",
            translation_key="flame_status",
            resource_id="/heatSources/flameStatus",
            name="Flame status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.RUNNING,
            icon="mdi:fire",
        ),
        BoschK40BinarySensorEntityDescription(
            key="smart_function_active",
            translation_key="smart_function_active",
            resource_id="/heatSources/smartFunction/active",
            name="Smart function active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:creation",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pv_contact_state",
            translation_key="pv_contact_state",
            resource_id="/heatSources/pvContactState",
            name="PV contact",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:solar-power",
        ),
        BoschK40BinarySensorEntityDescription(
            key="fallback_operation_status",
            translation_key="fallback_operation_status",
            resource_id="/heatSources/fallbackOperation/status",
            name="Fallback operation active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.PROBLEM,
            icon="mdi:alert-octagon",
        ),
        # System constraints & powers
        BoschK40BinarySensorEntityDescription(
            key="power_guard_active",
            translation_key="power_guard_active",
            resource_id="/system/powerGuard/active",
            name="Power Guard active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:shield-flash",
        ),
        BoschK40BinarySensorEntityDescription(
            key="power_limitation_active",
            translation_key="power_limitation_active",
            resource_id="/system/powerLimitation/active",
            name="Power limitation active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:speedometer-slow",
        ),
        BoschK40BinarySensorEntityDescription(
            key="silent_mode_status",
            translation_key="silent_mode_status",
            resource_id="/system/powerConstraints/silentMode/status",
            name="Silent mode active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:volume-mute",
        ),
        BoschK40BinarySensorEntityDescription(
            key="maintenance_mode_status",
            translation_key="maintenance_mode_status",
            resource_id="/system/powerConstraints/maintenanceMode/status",
            name="Maintenance mode",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:wrench",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_heating_block",
            translation_key="pc_heating_block",
            resource_id="/system/powerConstraints/externalInputs/heatingBlock/status",
            name="Heating blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:radiator-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_cooling_block",
            translation_key="pc_cooling_block",
            resource_id="/system/powerConstraints/externalInputs/coolingBlock/status",
            name="Cooling blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:snowflake-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_dhw_block",
            translation_key="pc_dhw_block",
            resource_id="/system/powerConstraints/externalInputs/dhwBlock/status",
            name="DHW blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:water-boiler-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_pv_status",
            translation_key="pc_pv_status",
            resource_id="/system/powerConstraints/externalInputs/pv/status",
            name="PV surplus active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:solar-power",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_additional_heater_block",
            translation_key="pc_additional_heater_block",
            resource_id="/system/powerConstraints/externalInputs/additionalHeaterBlock/status",
            name="Auxiliary heater blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:heating-coil-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_appliance_power_block",
            translation_key="pc_appliance_power_block",
            resource_id="/system/powerConstraints/externalInputs/appliancePowerBlock/status",
            name="Appliance power blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:power-plug-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_high_source_temp_stop_cooling",
            translation_key="pc_high_source_temp_stop_cooling",
            resource_id="/system/powerConstraints/highSourceTempStopCooling/status",
            name="High source temp cooling stop active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.COLD,
            icon="mdi:snowflake-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_high_source_temp_stop_heating",
            translation_key="pc_high_source_temp_stop_heating",
            resource_id="/system/powerConstraints/highSourceTempStopHeating/status",
            name="High source temp heating stop active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.HEAT,
            icon="mdi:fire-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_low_source_temp_stop_cooling",
            translation_key="pc_low_source_temp_stop_cooling",
            resource_id="/system/powerConstraints/lowSourceTempStopCooling/status",
            name="Low source temp cooling stop active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.COLD,
            icon="mdi:snowflake-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_low_source_temp_stop_heating",
            translation_key="pc_low_source_temp_stop_heating",
            resource_id="/system/powerConstraints/lowSourceTempStopHeating/status",
            name="Low source temp heating stop active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.HEAT,
            icon="mdi:fire-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_power_elec_desired",
            translation_key="pc_power_elec_desired",
            resource_id="/system/powerConstraints/powerElecDesired/status",
            name="Desired electrical power active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.POWER,
            icon="mdi:flash-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="pc_user_additional_heater_block",
            translation_key="pc_user_additional_heater_block",
            resource_id="/system/powerConstraints/userAdditionalHeaterBlock/status",
            name="User auxiliary heater blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:heating-coil-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="vt_dhw_high_price_enable",
            translation_key="vt_dhw_high_price_enable",
            resource_id="/system/variableTariff/dhw/highPriceEnable",
            name="Variable tariff DHW high price active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:cash-fast",
        ),
        BoschK40BinarySensorEntityDescription(
            key="vt_dhw_low_price_enable",
            translation_key="vt_dhw_low_price_enable",
            resource_id="/system/variableTariff/dhw/lowPriceEnable",
            name="Variable tariff DHW low price active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:cash-100",
        ),
        BoschK40BinarySensorEntityDescription(
            key="additional_heater_primary_status",
            translation_key="additional_heater_primary_status",
            resource_id="/heatSources/additionalHeater/primary/status",
            name="Auxiliary heater primary status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.RUNNING,
            icon="mdi:heating-coil",
        ),
        BoschK40BinarySensorEntityDescription(
            key="eheater_status",
            translation_key="eheater_status",
            resource_id="/heatSources/Source/eHeater/status",
            name="Electric auxiliary heater status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.RUNNING,
            icon="mdi:heating-coil",
        ),
        BoschK40BinarySensorEntityDescription(
            key="external_input_1_state",
            translation_key="external_input_1_state",
            resource_id="/heatSources/externalInputs/input1/state",
            name="External input 1",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:electric-switch",
        ),
        BoschK40BinarySensorEntityDescription(
            key="external_input_2_state",
            translation_key="external_input_2_state",
            resource_id="/heatSources/externalInputs/input2/state",
            name="External input 2",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:electric-switch",
        ),
        BoschK40BinarySensorEntityDescription(
            key="external_input_3_state",
            translation_key="external_input_3_state",
            resource_id="/heatSources/externalInputs/input3/state",
            name="External input 3",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:electric-switch",
        ),
        BoschK40BinarySensorEntityDescription(
            key="external_input_4_state",
            translation_key="external_input_4_state",
            resource_id="/heatSources/externalInputs/input4/state",
            name="External input 4",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:electric-switch",
        ),
        BoschK40BinarySensorEntityDescription(
            key="external_inputs_cooling_block",
            translation_key="external_inputs_cooling_block",
            resource_id="/heatSources/externalInputs/status/coolingBlock",
            name="External cooling blocked",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.COLD,
            icon="mdi:snowflake-off",
        ),
        BoschK40BinarySensorEntityDescription(
            key="power_constraints_power_guard_status",
            translation_key="power_constraints_power_guard_status",
            resource_id="/system/powerConstraints/powerGuard/status",
            name="PowerGuard status",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:shield-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="power_constraints_power_elec_limitation_status",
            translation_key="power_constraints_power_elec_limitation_status",
            resource_id="/system/powerConstraints/powerElecLimitation/status",
            name="Electrical power limitation active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:speedometer-slow",
        ),
        BoschK40BinarySensorEntityDescription(
            key="power_constraints_dhw_reduce_alarm",
            translation_key="power_constraints_dhw_reduce_alarm",
            resource_id="/system/powerConstraints/dhwReduceTempOnAlarm/status",
            name="DHW reduction on alarm active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            device_class=BinarySensorDeviceClass.PROBLEM,
            icon="mdi:water-boiler-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="power_constraints_appliance_power_limit",
            translation_key="power_constraints_appliance_power_limit",
            resource_id="/system/powerConstraints/externalInputs/appliancePowerLimit/status",
            name="Appliance power limit active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:flash-alert",
        ),
        BoschK40BinarySensorEntityDescription(
            key="variable_tariff_ch_optimization",
            translation_key="variable_tariff_ch_optimization",
            resource_id="/system/variableTariff/ch/optimization",
            name="Variable tariff heating optimization active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:tune",
        ),
        BoschK40BinarySensorEntityDescription(
            key="variable_tariff_dhw_optimization",
            translation_key="variable_tariff_dhw_optimization",
            resource_id="/system/variableTariff/dhw/optimization",
            name="Variable tariff DHW optimization active",
            target_device_type=DEV_TYPE_HEAT_SOURCE,
            icon="mdi:tune",
        ),
    ]

    # DHW circuit binary sensors
    for dhw in CANDIDATE_DHW_CIRCUITS:
        num = dhw.replace("dhw", "")
        dev_name = f"DHW {num}"
        descriptions.append(
            BoschK40BinarySensorEntityDescription(
                key=f"{dhw}_td_running_status",
                translation_key="thermal_disinfection_running",
                resource_id=f"/dhwCircuits/{dhw}/tdrunningStatus",
                name="Thermal disinfection active",
                target_device_type=DEV_TYPE_DHW_CIRCUIT,
                device_sub_id=dhw,
                device_name=dev_name,
                device_class=BinarySensorDeviceClass.RUNNING,
                icon="mdi:shield-bug-outline",
            )
        )

    # Heating circuit binary sensors
    for hc in CANDIDATE_HEATING_CIRCUITS:
        num = hc.replace("hc", "")
        dev_name = f"Heating circuit {num}"
        descriptions.extend([
            BoschK40BinarySensorEntityDescription(
                key=f"{hc}_pump_status",
                translation_key="heating_circuit_pump",
                resource_id=f"/heatingCircuits/{hc}/pumpStatus",
                name="Heating circuit pump",
                target_device_type=DEV_TYPE_HEATING_CIRCUIT,
                device_sub_id=hc,
                device_name=dev_name,
                device_class=BinarySensorDeviceClass.RUNNING,
                icon="mdi:pump",
            ),
            BoschK40BinarySensorEntityDescription(
                key=f"{hc}_open_window_status",
                translation_key="open_window_detection",
                resource_id=f"/heatingCircuits/{hc}/openWindowDetection/status",
                name="Open window detection",
                target_device_type=DEV_TYPE_HEATING_CIRCUIT,
                device_sub_id=hc,
                device_name=dev_name,
                device_class=BinarySensorDeviceClass.WINDOW,
                icon="mdi:window-open-variant",
            ),
        ])

    # Zone child lock
    for zone in CANDIDATE_ZONES:
        num = zone.replace("zone", "")
        dev_name = f"Zone {num}"
        descriptions.append(
            BoschK40BinarySensorEntityDescription(
                key=f"{zone}_child_lock",
                translation_key="child_lock",
                resource_id=f"/zones/{zone}/childLock",
                name="Child lock",
                target_device_type=DEV_TYPE_ZONE,
                device_sub_id=zone,
                device_name=dev_name,
                device_class=BinarySensorDeviceClass.LOCK,
                icon="mdi:lock-outline",
            )
        )

    # RF device connectivity
    for dev in CANDIDATE_DEVICES:
        num = dev.replace("device", "")
        dev_name = f"Device {num}"
        descriptions.extend([
            BoschK40BinarySensorEntityDescription(
                key=f"{dev}_rf_connection_status",
                translation_key="rf_connection_status",
                resource_id=f"/devices/{dev}/rfConnectionStatus",
                name="Connection status",
                target_device_type=DEV_TYPE_DEVICE,
                device_sub_id=dev,
                device_name=dev_name,
                device_class=BinarySensorDeviceClass.CONNECTIVITY,
                icon="mdi:signal",
            ),
            BoschK40BinarySensorEntityDescription(
                key=f"{dev}_rf_paired_status",
                translation_key="rf_paired_status",
                resource_id=f"/devices/{dev}/rfPairedStatus",
                name="Pairing status",
                target_device_type=DEV_TYPE_DEVICE,
                device_sub_id=dev,
                device_name=dev_name,
                icon="mdi:link-variant",
            ),
        ])

    return descriptions


def get_all_candidate_sensor_descriptions() -> list[BoschK40SensorEntityDescription]:
    """Return all known sensor descriptions across all candidates."""
    descriptions: list[BoschK40SensorEntityDescription] = []
    descriptions.extend(build_gateway_sensors())
    descriptions.extend(build_heat_source_global_sensors())

    for hs in CANDIDATE_HEAT_SOURCES:
        descriptions.extend(build_heat_source_unit_sensors(hs))

    for hc in CANDIDATE_HEATING_CIRCUITS:
        descriptions.extend(build_heating_circuit_sensors(hc))

    for dhw in CANDIDATE_DHW_CIRCUITS:
        descriptions.extend(build_dhw_circuit_sensors(dhw))

    for sc in CANDIDATE_SOLAR_CIRCUITS:
        descriptions.extend(build_solar_circuit_sensors(sc))

    for vz in CANDIDATE_VENTILATION_ZONES:
        descriptions.extend(build_ventilation_sensors(vz))

    descriptions.append(build_pool_sensor())

    for zone in CANDIDATE_ZONES:
        descriptions.extend(build_zone_sensors(zone))

    for dev in CANDIDATE_DEVICES:
        descriptions.extend(build_rf_device_sensors(dev))

    return descriptions


# ---------------------------------------------------------------------------
# DYNAMIC DESCRIPTION GENERATOR (for new or future devices/values)
# ---------------------------------------------------------------------------

SIGNAL_NAME_MAP: dict[str, tuple[str, SensorDeviceClass | None, SensorStateClass | None, Any]] = {
    # HybridManager (HM200) outdoor unit (ODU) monitor temperatures
    "HYBMAN.ODUMONITOR.JR0Temp": ("Low pressure temperature (JR0)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.JR1Temp": ("High pressure temperature (JR1)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TA4Temp": ("Condensate pan temperature (TA4)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TC0Temp": ("Return temperature (TC0)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TC3Temp": ("Condenser temperature (TC3)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TL2Temp": ("Air intake temperature (TL2)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TR1Temp": ("Compressor temperature (TR1)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TR3Temp": ("Condenser temperature heating (TR3)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TR4Temp": ("Condenser temperature cooling (TR4)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TR5Temp": ("Suction pipe temperature (TR5)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.ODUMONITOR.TR6Temp": ("Hot gas temperature (TR6)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.TempFlowHeatPump": ("Heat pump flow temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.TempReturnHeatPump": ("Heat pump return temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.TempSysReturn": ("System return temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.TempMaxHp": ("Heat pump maximum temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.HighestPermittedTemp": ("Highest permitted temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.LowOutdoorTempStopHeating": ("Min outdoor temperature heating limit", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.HighOutdoorTempStopHeating": ("Max outdoor temperature summer shut-off", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HYBMAN.PumpSpeedSetp": ("Pump speed setpoint", None, SensorStateClass.MEASUREMENT, "%"),
    "HYBMAN.ODUMONITOR.CompressorSpeedCurr": ("Outdoor unit compressor speed", None, SensorStateClass.MEASUREMENT, "%"),
    "HYBMAN.CAN.CompressorSetp": ("Compressor target speed", None, SensorStateClass.MEASUREMENT, "%"),
    "HYBMAN.CAN.PositionVR1": ("3-way valve position VR1", None, SensorStateClass.MEASUREMENT, "%"),
    "HYBMAN.TimeTillNextCompressorStart": ("Time until compressor start", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "HYBMAN.TimeTillNextCompressorStop": ("Time until compressor stop", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "HYBMAN.OpTimeCompressorHeating": ("Compressor runtime heating", SensorDeviceClass.DURATION, SensorStateClass.TOTAL_INCREASING, UnitOfTime.HOURS),
    "HYBMAN.OpTimeCompressorDHW": ("Compressor runtime DHW", SensorDeviceClass.DURATION, SensorStateClass.TOTAL_INCREASING, UnitOfTime.HOURS),
    "HYBMAN.SmartGridMode": ("Smart grid mode", None, None, None),
    "HYBMAN.EmergencyModeStatus": ("Emergency mode status", None, None, None),
    "SRC.OutdoorTemp": ("Outdoor temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SRC.IntFlowTemp": ("Boiler supply temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SRC.IntDHW.CylTemp": ("DHW cylinder temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SRC.Fan.ActualSpeed": ("Fan speed", None, SensorStateClass.MEASUREMENT, "rpm"),
    "SRC.FlameCurrent": ("Flame current", None, SensorStateClass.MEASUREMENT, "µA"),
    "SRC.DisplayCode": ("Display code", None, None, None),
    "SRC.CauseCode": ("Cause code", None, None, None),
    "HC1MOD.FlowTemp": ("Heating circuit supply temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.HC1.FlowTempSetp": ("Heating circuit supply temperature (setpoint)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.HC1.MaxFlowTempSetp": ("Max heating circuit supply temperature (setpoint)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.IntRoomTemp": ("Internal room temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.DampOutdTemp": ("Damped outdoor temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.HC1.HolidayMode": ("Holiday mode", None, None, None),
    "SC.HC1.DewPointTemperature": ("Dew point temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HC1ROOMREMOTE.DewPointTemperature": ("Dew point temperature (remote)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HC1ROOMREMOTE.IntRoomTemp": ("Room temperature (remote)", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "HC1ROOMREMOTE.RelativeHumidity": ("Relative humidity (remote)", SensorDeviceClass.HUMIDITY, SensorStateClass.MEASUREMENT, PERCENTAGE),
    "HC1ROOMREMOTE.RoomTempGradient": ("Room temperature gradient", None, SensorStateClass.MEASUREMENT, "K/min"),
    "SRC.HC1.FlowCtrl.PumpVolumeFlow": ("Heating circuit pump flow rate", SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, UnitOfVolumeFlowRate.LITERS_PER_HOUR),
    "SRC.HC1.FlowCtrl.ReqFlowTemp": ("Requested supply temperature", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.DHW1.HolidayMode": ("Holiday mode", None, None, None),
    "SC.DHW1.HolidayModeNew": ("Holiday mode", None, None, None),
    "SOLAR.HeatCount.Minus1DailySolarGain": ("Solar gain previous day", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, UnitOfEnergy.WATT_HOUR),
    "SOLAR.HeatCount.Minus1MonthlySolarGain": ("Solar gain previous month", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, UnitOfEnergy.WATT_HOUR),
    "SOLAR.HeatCount.Minus1YearlySolarGain": ("Solar gain previous year", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, UnitOfEnergy.KILO_WATT_HOUR),
    "SOLAR.HeatCount.TotalLastMinus1HourGain": ("Solar gain last hour", SensorDeviceClass.ENERGY, None, UnitOfEnergy.WATT_HOUR),

    # Seasonal optimization & CUHP signals
    "SC.SeasonOpt.Mode": ("Seasonal optimization mode", None, None, None),
    "SC.SeasonOpt.TimerStopHeatingSeason": ("Timer stop heating season", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "SC.HC1.LocSeasonOpt.TimerStopHeatingSeason": ("Timer stop heating season", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "SRC.CUHP.CH.GSOState": ("Heating operational state", None, None, None),
    "SRC.CUHP.StartUpCheck": ("Startup check status", None, None, None),
    "SRC.CUHP.SmartGridMode": ("Smart grid mode", None, None, None),
    "SRC.IntDHW.HeatUpActive": ("DHW heat-up state", None, None, None),

    # Boiler (MC110), heating circuit and solar
    "SRC.RelativeTime": ("Relative operating time boiler", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "SRC.SystemPowerSetp": ("Boiler modulation setpoint", None, SensorStateClass.MEASUREMENT, "%"),
    "SRC.SystemPumpPressureDifference": ("System pump pressure difference", SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT, UnitOfPressure.MBAR),
    "SRC.SystemPumpVolumeFlow": ("System pump flow rate", SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, UnitOfVolumeFlowRate.LITERS_PER_HOUR),
    "SC.HC1.RTSD.CurrentRoomTempSetp": ("Current room temperature setpoint", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, UnitOfTemperature.CELSIUS),
    "SC.HC1.CurrentOpStatus": ("Heating circuit operation status", None, None, None),
    "SC.HC1.WDC.RoomInfluence": ("Heating circuit room influence", None, SensorStateClass.MEASUREMENT, UnitOfTemperature.KELVIN),
    "SC.HC1.WDC.SolarInfluence": ("Heating circuit solar influence", None, SensorStateClass.MEASUREMENT, UnitOfTemperature.KELVIN),
    "SC.RTC.RelativeTimer": ("Relative operating time system controller", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "SOLAR.ActuatorStatistics.PumpRuntimeBasicFunction1": ("Solar pump runtime", SensorDeviceClass.DURATION, None, UnitOfTime.MINUTES),
    "HC1MOD.FlowCtrl.MixerPosition": ("Mixer position", None, SensorStateClass.MEASUREMENT, "%"),
    # EEBus (Gateway)
    "GWEEBUS.CEM.ID": ("EEBus CEM ID", None, None, None),
    "GWEEBUS.CEM.SKI": ("EEBus CEM SKI", None, None, None),
    "GWEEBUS.Status": ("EEBus Status", None, None, None),
    "GWEEBUS.CommissioningStatus": ("EEBus commissioning status", None, None, None),
}

SIGNAL_BINARY_MAP: dict[str, tuple[str, BinarySensorDeviceClass | None, str | None]] = {
    # HybridManager (HM200)
    "HYBMAN.PumpOn": ("Pump active", BinarySensorDeviceClass.RUNNING, "mdi:water-pump"),
    "HYBMAN.CAN.DefrostActive": ("Defrost active", BinarySensorDeviceClass.RUNNING, "mdi:snowflake-melt"),
    "HYBMAN.CAN.FourWayValveActive": ("4-way valve active", BinarySensorDeviceClass.OPENING, "mdi:valve"),
    "HYBMAN.CAN.DripPanHeaterActive": ("Drip pan heater active", BinarySensorDeviceClass.RUNNING, "mdi:heating-coil"),
    "HYBMAN.LowNoiseModeActive": ("Silent mode active", None, "mdi:volume-mute"),
    "HYBMAN.HeatUpSequence": ("Heat-up sequence active", BinarySensorDeviceClass.RUNNING, "mdi:fire"),
    "HYBMAN.CompSpeedLimitedDueToSilentMode": ("Compressor limited due to silent mode", None, "mdi:speedometer-slow"),
    "HYBMAN.LowOutdoorTempStopHeating": ("Heating stopped low outdoor temperature", None, "mdi:thermometer-chevron-down"),
    "HYBMAN.HighestPermittedTemp": ("Highest permitted temperature exceeded", BinarySensorDeviceClass.PROBLEM, "mdi:thermometer-alert"),
    "HYBMAN.HighOutdoorTempStopHeating": ("Heating stopped high outdoor temperature (summer)", None, "mdi:thermometer-chevron-up"),
    "HYBMAN.BackupBlockingActive": ("Backup blocking active", None, "mdi:radiator-off"),

    # Boiler (MC110 / burner)
    "SRC.RelayStatus.3WayValve": ("Boiler 3-way valve", BinarySensorDeviceClass.OPENING, "mdi:valve"),
    "SRC.DigInput.AirPressureSwitch": ("Boiler air pressure switch", BinarySensorDeviceClass.PROBLEM, "mdi:air-filter"),
    "SRC.AutoFillingActive": ("Automatic filling active", BinarySensorDeviceClass.RUNNING, "mdi:water-pump"),
    "SRC.RelayStatus.CHPump": ("Boiler heating circuit pump", BinarySensorDeviceClass.RUNNING, "mdi:pump"),
    "SRC.OpStatus.ChimneySweeper": ("Chimney sweeper mode", None, "mdi:radiator"),
    "SRC.IntDHW.CircPumpStatus": ("DHW circulation pump", BinarySensorDeviceClass.RUNNING, "mdi:pump"),
    "SRC.IntDHW.DHURunning": ("DHW heating active", BinarySensorDeviceClass.RUNNING, "mdi:water-boiler"),
    "SRC.DigInput.ExtCutOff": ("Boiler external cutoff", BinarySensorDeviceClass.POWER, "mdi:power-off"),
    "SRC.IntDHW.ExtraActive": ("DHW extra charge active", BinarySensorDeviceClass.RUNNING, "mdi:water-plus"),
    "SRC.RelayStatus.Fan": ("Boiler fan", BinarySensorDeviceClass.RUNNING, "mdi:fan"),
    "SRC.RelayStatus.GasValve1": ("Boiler gas valve 1", BinarySensorDeviceClass.OPENING, "mdi:valve-closed"),
    "SRC.RelayStatus.GasValve2": ("Boiler gas valve 2", BinarySensorDeviceClass.OPENING, "mdi:valve-closed"),
    "SRC.DigInput.OilTemperatureHigh": ("Oil temperature high", BinarySensorDeviceClass.PROBLEM, "mdi:alert-circle"),
    "SRC.IntDHW.HeatUpActive": ("DHW heat-up active", BinarySensorDeviceClass.RUNNING, "mdi:water-boiler-alert"),

    # Heating Circuit & System Controller
    "SC.HC1.RTSD.PreventionEcoModeActive": ("Frost protection eco mode active", None, "mdi:snowflake-check"),
    "SC.HC1.FPD.Active": ("Frost protection active", None, "mdi:snowflake-alert"),
    "SC.DHW1.SD.ExtraActive": ("DHW extra charge active", BinarySensorDeviceClass.RUNNING, "mdi:water-boiler"),
    "SC.DHW1.HolidayAutoTD": ("Holiday automatic thermal disinfection", None, "mdi:shield-bug-outline"),
    "SC.HC1.RoTempSetpOpt.HeatUpStatus": ("Fast heat-up active", BinarySensorDeviceClass.RUNNING, "mdi:fire"),
    "HC1MOD.FlowCtrl.PumpRequest": ("Pump request", BinarySensorDeviceClass.RUNNING, "mdi:pump"),
    "SRC.HC1.FlowCtrl.PumpRequest": ("Pump request", BinarySensorDeviceClass.RUNNING, "mdi:pump"),
    "SRC.CUHP.CH.HC1PumpRelay": ("Heating circuit pump relay", BinarySensorDeviceClass.RUNNING, "mdi:pump"),

    # Heat pump CUHP status & external blocks
    "SRC.CUHP.Additional.ExternBlocked": ("Auxiliary heater externally blocked", None, "mdi:heating-coil-off"),
    "SRC.CUHP.CH.ExternBlocked": ("Heating externally blocked", None, "mdi:radiator-off"),
    "SRC.CUHP.DHW.ExternBlocked": ("DHW externally blocked", None, "mdi:water-boiler-off"),
    "SRC.CUHP.Cooling.Active": ("Cooling active", BinarySensorDeviceClass.COLD, "mdi:snowflake"),
}


_SIGNAL_HC_RE = re.compile(r"^(?:SC\.)?HC(\d+)(?:MOD|ROOMREMOTE)?(?:\.|$)")
_SIGNAL_SRC_HC_RE = re.compile(r"^SRC\.(?:CUHP\.CH\.)?HC(\d+)(?:\.|PumpRelay$)")
_SIGNAL_DHW_RE = re.compile(r"^(?:SC\.)?DHW(\d+)(?:MOD)?(?:\.|$)")


def _normalize_circuit_signal_id(sig_id: str) -> str:
    """Normalize multi-circuit signal IDs (e.g. SC.HC2.*, HC2MOD.*, SRC.HC2.*, SC.DHW2.*) to circuit 1 for map lookup."""
    if _SIGNAL_HC_RE.match(sig_id):
        return re.sub(r"^((?:SC\.)?HC)\d+", r"\g<1>1", sig_id, count=1)
    if _SIGNAL_SRC_HC_RE.match(sig_id):
        return re.sub(r"^(SRC\.(?:CUHP\.CH\.)?HC)\d+", r"\g<1>1", sig_id, count=1)
    if _SIGNAL_DHW_RE.match(sig_id):
        return re.sub(r"^((?:SC\.)?DHW)\d+", r"\g<1>1", sig_id, count=1)
    return sig_id


def _determine_target_device(resource_id: str) -> tuple[str, str | None, str | None]:
    """Determine (target_device_type, device_sub_id, device_name) from resource path."""
    cleaned_path = resource_id.strip("/")
    parts = cleaned_path.split("/")

    dev_type = DEV_TYPE_HEAT_SOURCE
    sub_id = None
    dev_name = None

    if parts[0] == "gateway":
        dev_type = DEV_TYPE_GATEWAY
    elif parts[0] == "heatingCircuits" and len(parts) >= 2:
        dev_type = DEV_TYPE_HEATING_CIRCUIT
        sub_id = parts[1]
        dev_name = f"Heating circuit {sub_id.replace('hc', '')}"
    elif parts[0] == "dhwCircuits" and len(parts) >= 2:
        dev_type = DEV_TYPE_DHW_CIRCUIT
        sub_id = parts[1]
        dev_name = f"DHW {sub_id.replace('dhw', '')}"
    elif parts[0] == "solarCircuits" and len(parts) >= 2:
        dev_type = DEV_TYPE_SOLAR_CIRCUIT
        sub_id = parts[1]
        dev_name = f"Solar circuit {sub_id.replace('sc', '')}"
    elif parts[0] == "ventilation" and len(parts) >= 2:
        dev_type = DEV_TYPE_VENTILATION
        sub_id = parts[1]
        dev_name = f"Ventilation {sub_id}"
    elif parts[0] == "zones" and len(parts) >= 2:
        dev_type = DEV_TYPE_ZONE
        sub_id = parts[1]
        dev_name = f"Zone {sub_id.replace('zone', '')}"
    elif parts[0] == "devices" and len(parts) >= 2:
        dev_type = DEV_TYPE_DEVICE
        sub_id = parts[1]
        dev_name = f"Device {sub_id.replace('device', '')}"
    elif parts[0] == "heatSources" and len(parts) >= 2 and parts[1].startswith("hs"):
        dev_type = DEV_TYPE_HEAT_SOURCE
        sub_id = parts[1]
        dev_name = f"Heat source {sub_id.upper()}"
    elif parts[0] == "signals" and len(parts) >= 2:
        sig_id = parts[1]
        if sig_id.startswith("HYBMAN.ODUMONITOR"):
            dev_type = DEV_TYPE_HEAT_SOURCE
            sub_id = "hs2"
            dev_name = "Heat pump"
        elif sig_id.startswith("HYBMAN"):
            dev_type = DEV_TYPE_HEAT_SOURCE
            sub_id = "hybman"
            dev_name = "HybridManager"
        elif (src_hc_match := _SIGNAL_SRC_HC_RE.match(sig_id)) is not None:
            dev_type = DEV_TYPE_HEATING_CIRCUIT
            sub_id = f"hc{src_hc_match.group(1)}"
            dev_name = f"Heating circuit {src_hc_match.group(1)}"
        elif sig_id.startswith("SRC"):
            dev_type = DEV_TYPE_HEAT_SOURCE
            sub_id = "kessel"
            dev_name = "Boiler"
        elif (hc_match := _SIGNAL_HC_RE.match(sig_id)) is not None:
            dev_type = DEV_TYPE_HEATING_CIRCUIT
            sub_id = f"hc{hc_match.group(1)}"
            dev_name = f"Heating circuit {hc_match.group(1)}"
        elif sig_id.startswith("SC.HC."):
            dev_type = DEV_TYPE_HEATING_CIRCUIT
            sub_id = "hc1"
            dev_name = "Heating circuit 1"
        elif (dhw_match := _SIGNAL_DHW_RE.match(sig_id)) is not None:
            dev_type = DEV_TYPE_DHW_CIRCUIT
            sub_id = f"dhw{dhw_match.group(1)}"
            dev_name = f"DHW {dhw_match.group(1)}"
        elif sig_id.startswith("SC.DHW"):
            dev_type = DEV_TYPE_DHW_CIRCUIT
            sub_id = "dhw1"
            dev_name = "DHW 1"
        elif sig_id.startswith("SOLAR"):
            dev_type = DEV_TYPE_SOLAR_CIRCUIT
            sub_id = "sc1"
            dev_name = "Solar circuit 1"
        elif sig_id.startswith("GWEEBUS"):
            dev_type = DEV_TYPE_GATEWAY
            sub_id = None
            dev_name = "Gateway"
        else:
            dev_type = DEV_TYPE_HEAT_SOURCE
            sub_id = "hybman"
            dev_name = "HybridManager"
    elif parts[0] == "pool":
        dev_type = DEV_TYPE_POOL

    return dev_type, sub_id, dev_name


def is_boolean_endpoint(
    resource_id: str,
    res_data: dict[str, Any],
) -> bool:
    """Determine whether an endpoint is a boolean entity."""
    # 1. Check known binary signals mapping first
    parts = resource_id.strip("/").split("/")
    if parts[0] == "signals" and len(parts) >= 2:
        sig_id = parts[1]
        if sig_id in SIGNAL_BINARY_MAP or _normalize_circuit_signal_id(sig_id) in SIGNAL_BINARY_MAP:
            return True

    # 2. Check Bosch type
    type_str = str(res_data.get("type", "")).lower()
    if type_str in ("booleanvalue", "boolvalue", "boolean", "bool"):
        return True

    # 3. Check Python bool
    val = res_data.get("value")
    if isinstance(val, bool):
        return True

    # 4. Check allowedValues
    allowed = res_data.get("allowedValues")
    if isinstance(allowed, list) and len(allowed) == 2:
        norm = {str(x).strip().lower() for x in allowed}
        if norm in (
            {"true", "false"},
            {"on", "off"},
            {"yes", "no"},
            {"active", "inactive"},
            {"enabled", "disabled"},
            {"1", "0"},
        ):
            return True

    # 5. Check string values if exactly true/false
    if isinstance(val, str):
        val_clean = val.strip().lower()
        if val_clean in ("true", "false"):
            return True
        # "on"/"off" is boolean if allowedValues is either absent or length 2
        if val_clean in ("on", "off"):
            if not allowed or (isinstance(allowed, list) and len(allowed) <= 2):
                return True

    # 6. Check signal naming conventions
    res_lower = resource_id.lower()
    if "/signals/" in res_lower:
        keywords = (
            "relaystatus.",
            "diginput.",
            ".active",
            "autofillingactive",
            "pumpon",
            "dhurunning",
            "circpumpstatus",
            "heatupsequence",
            "pumprequest",
            "chimneysweeper",
        )
        if any(k in res_lower for k in keywords):
            return True

    return False


def _lang_code(lang: str | None) -> str:
    """Return the base language code (e.g. "nl" for "nl-BE")."""
    return (lang or "en").split("-")[0].lower()


_TRANSLATION_CACHE: dict[str, dict[str, Any]] = {}


def _load_translations(lang_code: str) -> dict[str, Any]:
    """Return cached translation dict, loading synchronously only if not yet preloaded."""
    if lang_code not in _TRANSLATION_CACHE:
        try:
            translations_path = Path(__file__).parent / "translations" / f"{lang_code}.json"
            with open(translations_path, "r", encoding="utf-8") as f:
                _TRANSLATION_CACHE[lang_code] = json.load(f)
        except Exception:
            _TRANSLATION_CACHE[lang_code] = {}
    return _TRANSLATION_CACHE[lang_code]


async def async_preload_translations(hass: Any) -> None:
    """Preload translation files in an executor thread to avoid blocking the event loop."""
    lang = _lang_code(getattr(hass.config, "language", "en"))
    codes_to_load = [c for c in dict.fromkeys((lang, "en", "de", "nl", "es")) if c not in _TRANSLATION_CACHE]
    if not codes_to_load:
        return

    def _read_all() -> None:
        for code in codes_to_load:
            _load_translations(code)

    await hass.async_add_executor_job(_read_all)


def translate_device_term(text: str, lang: str | None) -> str:
    """Translate English device terms (e.g. "Heating circuit 1") using translations/<lang>.json."""
    device_terms = _load_translations(_lang_code(lang)).get("device_terms", {})
    if isinstance(device_terms, dict):
        for en_term, local_term in device_terms.items():
            if isinstance(local_term, str):
                text = text.replace(en_term, local_term)
    return text


def translate_state_value(val: Any, lang: str | None) -> Any:
    """Translate formatted English sensor state values using translations/<lang>.json."""
    if not isinstance(val, str):
        return val
    state_map = _load_translations(_lang_code(lang)).get("state_values", {})
    if not isinstance(state_map, dict) or not state_map:
        return val
    if val in state_map and isinstance(state_map[val], str):
        return state_map[val]
    if val.endswith(" active") and isinstance(state_map.get("_active_suffix"), str):
        return f"{val[:-7]}{state_map['_active_suffix']}"
    if val.endswith(" errors") and isinstance(state_map.get("_errors_suffix"), str):
        return f"{val[:-7]}{state_map['_errors_suffix']}"
    if val.startswith("Mode ") and "(" not in val and isinstance(state_map.get("_mode_prefix"), str):
        return f"{state_map['_mode_prefix']}{val[5:]}"
    return val


def translate_fallback_name(name: str, lang: str | None) -> str:
    """Translate dynamic fallback entity names using translations/<lang>.json."""
    code = _lang_code(lang)
    text = translate_device_term(name, code)
    word_map = _load_translations(code).get("fallback_words", {})
    if not isinstance(word_map, dict) or not word_map:
        return text
    return " ".join(word_map.get(w, w) for w in text.split())


def get_translated_name(
    platform: str,
    translation_key: str | None,
    lang: str = "en",
    device_name: str | None = None,
) -> str | None:
    """Return translated entity name from translation files.

    Falls back to English when the language has no translation file or no entry for the key.
    """
    if not translation_key:
        return None
    lang_code = _lang_code(lang)

    name = None
    for code in dict.fromkeys((lang_code, "en")):
        entity_data = (
            _load_translations(code)
            .get("entity", {})
            .get(platform, {})
            .get(translation_key)
        )
        if isinstance(entity_data, dict) and entity_data.get("name"):
            name = entity_data["name"]
            break
    if not name:
        return None

    return name


def create_dynamic_binary_sensor_description(
    resource_id: str,
    res_data: dict[str, Any],
) -> BoschK40BinarySensorEntityDescription:
    """Generate a binary sensor description dynamically from raw endpoint data."""
    cleaned_path = resource_id.strip("/")
    parts = cleaned_path.split("/")

    dev_type, sub_id, dev_name = _determine_target_device(resource_id)

    device_class: BinarySensorDeviceClass | None = None
    icon: str | None = None
    full_name: str | None = None

    trans_key: str | None = None
    if parts[0] == "signals" and len(parts) >= 2:
        sig_id = parts[1]
        map_sig_id = sig_id if sig_id in SIGNAL_BINARY_MAP else _normalize_circuit_signal_id(sig_id)
        if map_sig_id in SIGNAL_BINARY_MAP:
            trans_key = map_sig_id.lower().replace(".", "_")
            full_name, device_class, icon = SIGNAL_BINARY_MAP[map_sig_id]
        else:
            clean_leaf = sig_id.split(".")[-1]
            readable_leaf = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", clean_leaf)
            readable_leaf = re.sub(r"([a-z\d])([A-Z])", r"\1 \2", readable_leaf).strip().title()
            full_name = readable_leaf
    else:
        leaf_name = parts[-1]
        readable_leaf = re.sub(r"([A-Z])", r" \1", leaf_name).strip().title()
        full_name = readable_leaf

    res_lower = resource_id.lower()

    if device_class is None:
        if (
            "pump" in res_lower
            or "running" in res_lower
            or "active" in res_lower
            or "heatup" in res_lower
            or "defrost" in res_lower
            or "fan" in res_lower
        ):
            device_class = BinarySensorDeviceClass.RUNNING
        elif (
            "problem" in res_lower
            or "alarm" in res_lower
            or "error" in res_lower
            or "fault" in res_lower
            or "switch" in res_lower
        ):
            device_class = BinarySensorDeviceClass.PROBLEM
        elif "valve" in res_lower:
            device_class = BinarySensorDeviceClass.OPENING
        elif "cooling" in res_lower:
            device_class = BinarySensorDeviceClass.COLD
        elif "heating" in res_lower:
            device_class = BinarySensorDeviceClass.HEAT
        elif "power" in res_lower or "cutoff" in res_lower or "cut_off" in res_lower:
            device_class = BinarySensorDeviceClass.POWER
        elif "connect" in res_lower:
            device_class = BinarySensorDeviceClass.CONNECTIVITY
        elif "lock" in res_lower:
            device_class = BinarySensorDeviceClass.LOCK

    if icon is None:
        if "pump" in res_lower:
            icon = "mdi:water-pump"
        elif "fan" in res_lower:
            icon = "mdi:fan"
        elif "valve" in res_lower:
            icon = "mdi:valve"
        elif "defrost" in res_lower:
            icon = "mdi:snowflake-melt"
        elif "heat" in res_lower:
            icon = "mdi:fire"
        elif "switch" in res_lower:
            icon = "mdi:toggle-switch"
        elif "power" in res_lower:
            icon = "mdi:flash"

    return BoschK40BinarySensorEntityDescription(
        key=f"dyn_{cleaned_path.replace('/', '_').replace('.', '_')}",
        resource_id=resource_id,
        name=full_name,
        translation_key=trans_key,
        target_device_type=dev_type,
        device_sub_id=sub_id,
        device_name=dev_name,
        device_class=device_class,
        icon=icon,
    )


def create_dynamic_sensor_description(
    resource_id: str,
    res_data: dict[str, Any],
) -> BoschK40SensorEntityDescription:
    """Generate a sensor description dynamically from raw endpoint data.

    Allows any new device or future endpoint to be added automatically without code changes.
    """
    cleaned_path = resource_id.strip("/")
    parts = cleaned_path.split("/")

    dev_type, sub_id, dev_name = _determine_target_device(resource_id)

    # 2. Determine Unit, DeviceClass & StateClass
    unit = res_data.get("unitOfMeasure") or res_data.get("unit")
    device_class = None
    state_class = None

    if unit in ("C", "°C"):
        device_class = SensorDeviceClass.TEMPERATURE
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfTemperature.CELSIUS
    elif unit in ("K", "Kelvin"):
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfTemperature.KELVIN
    elif unit == "%":
        state_class = SensorStateClass.MEASUREMENT
        unit = PERCENTAGE
        if "humidity" in resource_id.lower():
            device_class = SensorDeviceClass.HUMIDITY
    elif unit in ("bar", "mbar"):
        device_class = SensorDeviceClass.PRESSURE
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfPressure.MBAR if unit == "mbar" else UnitOfPressure.BAR
    elif unit in ("W", "kW"):
        device_class = SensorDeviceClass.POWER
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfPower.WATT if unit == "W" else UnitOfPower.KILO_WATT
    elif unit in ("Wh", "wh", "kWh"):
        device_class = SensorDeviceClass.ENERGY
        state_class = SensorStateClass.TOTAL_INCREASING
        unit = UnitOfEnergy.WATT_HOUR if unit.lower() == "wh" else UnitOfEnergy.KILO_WATT_HOUR
    elif unit in ("s", "mins", "hours"):
        device_class = SensorDeviceClass.DURATION
        unit = (
            UnitOfTime.SECONDS if unit == "s"
            else UnitOfTime.MINUTES if unit == "mins"
            else UnitOfTime.HOURS
        )
    elif unit in ("ppm",):
        device_class = SensorDeviceClass.AQI
        state_class = SensorStateClass.MEASUREMENT
        unit = "ppm"
    elif unit in ("db", "dBm"):
        device_class = SensorDeviceClass.SIGNAL_STRENGTH
        state_class = SensorStateClass.MEASUREMENT
        unit = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    elif unit in ("l/h", "L/h"):
        device_class = SensorDeviceClass.VOLUME_FLOW_RATE
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfVolumeFlowRate.LITERS_PER_HOUR
    elif unit in ("l/min", "L/min"):
        device_class = SensorDeviceClass.VOLUME_FLOW_RATE
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfVolumeFlowRate.LITERS_PER_MINUTE
    elif unit in ("m3/h", "m³/h"):
        device_class = SensorDeviceClass.VOLUME_FLOW_RATE
        state_class = SensorStateClass.MEASUREMENT
        unit = UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR

    # 3. Create readable name
    trans_key: str | None = None
    if parts[0] == "signals" and len(parts) >= 2:
        sig_id = parts[1]
        map_sig_id = sig_id if sig_id in SIGNAL_NAME_MAP else _normalize_circuit_signal_id(sig_id)
        if map_sig_id in SIGNAL_NAME_MAP:
            trans_key = map_sig_id.lower().replace(".", "_")
            friendly_name, mapped_class, mapped_state, mapped_unit = SIGNAL_NAME_MAP[map_sig_id]
            if mapped_class:
                device_class = mapped_class
            if mapped_state:
                state_class = mapped_state
            if mapped_unit:
                unit = mapped_unit
            full_name = friendly_name
        else:
            clean_leaf = sig_id.split(".")[-1]
            readable_leaf = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", clean_leaf)
            readable_leaf = re.sub(r"([a-z\d])([A-Z])", r"\1 \2", readable_leaf).strip().title()
            if readable_leaf.lower().endswith("temp") or "temperature" in readable_leaf.lower():
                if not device_class:
                    device_class = SensorDeviceClass.TEMPERATURE
                    state_class = SensorStateClass.MEASUREMENT
                    unit = UnitOfTemperature.CELSIUS
            full_name = readable_leaf
    else:
        leaf_name = parts[-1]
        readable_leaf = re.sub(r"([A-Z])", r" \1", leaf_name).strip().title()
        full_name = readable_leaf

    value_fn = None
    icon = None
    res_lower = resource_id.lower()
    raw_state_map = res_data.get("state")
    has_enum_state_map = isinstance(raw_state_map, dict) and any(
        k.lower() != "invalid" for k in raw_state_map
    )
    if "smartgridmode" in res_lower:
        if not has_enum_state_map:
            value_fn = parse_smart_grid_mode
        icon = "mdi:transmission-tower"
    elif "overallstatus" in res_lower:
        if "dhw" in res_lower:
            value_fn = parse_dhw_overall_status
            icon = "mdi:water-boiler"
        else:
            value_fn = parse_hc_overall_status
            icon = "mdi:radiator"
    elif "holidaymode" in res_lower:
        if not has_enum_state_map:
            value_fn = parse_holiday_mode
        icon = "mdi:bag-suitcase"
    elif "suwimode" in res_lower:
        value_fn = parse_su_wi_mode
        icon = "mdi:weather-sunny-alert"
    elif "compressorspeed" in res_lower:
        icon = "mdi:speedometer"
    elif "compressor" in res_lower:
        icon = "mdi:heat-pump"
    elif "pumpspeed" in res_lower:
        icon = "mdi:speedometer"
    elif "pump" in res_lower:
        icon = "mdi:water-pump"
    elif "fan" in res_lower:
        icon = "mdi:fan"
    elif device_class == SensorDeviceClass.TEMPERATURE:
        icon = "mdi:thermometer"
    elif device_class == SensorDeviceClass.ENERGY:
        icon = "mdi:lightning-bolt"

    suggested_unit = None
    suggested_precision = None
    if device_class == SensorDeviceClass.DURATION and unit == UnitOfTime.SECONDS:
        suggested_unit = UnitOfTime.HOURS
        suggested_precision = 1

    return BoschK40SensorEntityDescription(
        key=f"dyn_{cleaned_path.replace('/', '_').replace('.', '_')}",
        resource_id=resource_id,
        name=full_name,
        translation_key=trans_key,
        target_device_type=dev_type,
        device_sub_id=sub_id,
        device_name=dev_name,
        device_class=device_class,
        state_class=state_class,
        native_unit_of_measurement=unit,
        suggested_unit_of_measurement=suggested_unit,
        suggested_display_precision=suggested_precision,
        icon=icon,
        value_fn=value_fn,
    )
