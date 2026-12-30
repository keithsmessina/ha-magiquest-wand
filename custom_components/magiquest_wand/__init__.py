import asyncio
import glob
import logging
import os
import wave

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, Event, callback

from .const import (
    DOMAIN,
    CONF_ENTITIES,
    CONF_UDP_PORT,
    CONF_ADMIN_SECONDS,
    CONF_ENABLE_FIZZLE,
    DEFAULT_UDP_PORT,
    DEFAULT_ADMIN_SECONDS,
    DEFAULT_ENABLE_FIZZLE,
)

_LOGGER = logging.getLogger(__name__)

class WandAudioUDPProtocol(asyncio.DatagramProtocol):
    def __init__(self, hass: HomeAssistant, base_dir: str) -> None:
        self.hass = hass
        self.base_dir = base_dir
        self._frames: list[bytes] = []
        self._current_word = "unknown"
        self._flush_handle: asyncio.TimerHandle | None = None

    def datagram_received(self, data: bytes, addr) -> None:
        if b"|" in data[:32]:
            tag, pcm = data.split(b"|", 1)
            word = tag.decode("utf-8", errors="ignore").strip() or "unknown"
            word = "".join(c for c in word if c.isalnum() or c in ("_", "-"))
            if self._frames and word != self._current_word:
                self._flush_buffer()
            self._current_word = word
            self._frames.append(pcm)
        else:
            self._frames.append(data)

        if self._flush_handle is not None:
            self._flush_handle.cancel()
        self._flush_handle = self.hass.loop.call_later(0.6, self._flush_buffer)

    def _flush_buffer(self) -> None:
        if not self._frames:
            return
        pcm_bytes = b"".join(self._frames)
        word = self._current_word
        self._frames.clear()
        self._flush_handle = None
        self.hass.async_add_executor_job(self._write_wav, word, pcm_bytes)

    def _write_wav(self, word: str, pcm_bytes: bytes) -> None:
        word_dir = os.path.join(self.base_dir, word)
        os.makedirs(word_dir, exist_ok=True)
        next_idx = len(glob.glob(os.path.join(word_dir, "*.wav"))) + 1
        filepath = os.path.join(word_dir, f"{word}_real_{next_idx:03d}.wav")
        with wave.open(filepath, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(pcm_bytes)
        _LOGGER.info("Saved wand training clip: %s (%d bytes)", filepath, len(pcm_bytes))

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    cfg = {**entry.data, **entry.options}
    target_entities: list[str] = cfg.get(CONF_ENTITIES, [])
    udp_port: int = int(cfg.get(CONF_UDP_PORT, DEFAULT_UDP_PORT))
    admin_seconds: int = int(cfg.get(CONF_ADMIN_SECONDS, DEFAULT_ADMIN_SECONDS))
    enable_fizzle: bool = bool(cfg.get(CONF_ENABLE_FIZZLE, DEFAULT_ENABLE_FIZZLE))

    state_tracker = {"was_on": False, "active_task": None}

    media_dir = "/media/magiquest_training" if os.path.isdir("/media") else hass.config.path("media", "magiquest_training")
    transport = None
    try:
        transport, _ = await hass.loop.create_datagram_endpoint(
            lambda: WandAudioUDPProtocol(hass, media_dir),
            local_addr=("0.0.0.0", udp_port),
            allow_broadcast=True,
        )
    except OSError as err:
        _LOGGER.warning(
            "Could not bind UDP training port %s (%s); wand spell actions will still run.",
            udp_port,
            err,
        )

    def any_target_on() -> bool:
        return any(hass.states.is_state(ent, "on") for ent in target_entities)

    async def set_targets(turn_on: bool) -> None:
        if not target_entities:
            return
        service = "turn_on" if turn_on else "turn_off"
        await hass.services.async_call(
            "homeassistant", service, {"entity_id": target_entities}, blocking=True
        )

    async def toggle_targets() -> None:
        if not target_entities:
            return
        await hass.services.async_call(
            "homeassistant", "toggle", {"entity_id": target_entities}, blocking=True
        )

    async def run_admin_pulse() -> None:
        try:
            cycles = max(1, round(admin_seconds / 2.0))
            for _ in range(cycles):
                await toggle_targets()
                await asyncio.sleep(1.0)
                await toggle_targets()
                await asyncio.sleep(1.0)
            await set_targets(state_tracker["was_on"])
        except asyncio.CancelledError:
            pass

    async def run_confirm_blinks() -> None:
        try:
            for _ in range(3):
                await toggle_targets()
                await asyncio.sleep(0.25)
                await toggle_targets()
                await asyncio.sleep(0.25)
            await set_targets(state_tracker["was_on"])
        except asyncio.CancelledError:
            pass

    async def run_fizzle() -> None:
        try:
            await set_targets(True)
            await asyncio.sleep(0.22)
            await set_targets(False)
            await asyncio.sleep(0.18)
            await set_targets(True)
            await asyncio.sleep(0.12)
            await set_targets(False)
        except asyncio.CancelledError:
            pass

    @callback
    def handle_wand_action(event: Event) -> None:
        action = str(event.data.get("action", "")).lower().strip()
        wand_id = event.data.get("wand_id", "unknown")
        _LOGGER.info("MagiQuest wand %s -> action '%s'", wand_id, action)

        if state_tracker["active_task"] and not state_tracker["active_task"].done():
            state_tracker["active_task"].cancel()

        if action == "admin_start":
            state_tracker["was_on"] = any_target_on()
            state_tracker["active_task"] = hass.async_create_task(run_admin_pulse())
        elif action in ("wand_added", "wand_removed"):
            state_tracker["active_task"] = hass.async_create_task(run_confirm_blinks())
        elif action == "admin_end":
            state_tracker["active_task"] = hass.async_create_task(
                set_targets(state_tracker["was_on"])
            )
        elif action == "lumos":
            state_tracker["active_task"] = hass.async_create_task(set_targets(True))
        elif action == "nox":
            state_tracker["active_task"] = hass.async_create_task(set_targets(False))
        elif action == "fizzle" and enable_fizzle:
            state_tracker["active_task"] = hass.async_create_task(run_fizzle())

    unsub_event = hass.bus.async_listen("esphome.wand_action", handle_wand_action)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "transport": transport,
        "unsub_event": unsub_event,
    }
    return True

async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if data:
        data["unsub_event"]()
        if data["transport"] is not None:
            data["transport"].close()
    return True
