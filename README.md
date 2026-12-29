# MagiQuest Magic Wand Controller for Home Assistant & ESPHome

Turn any authentic **MagiQuest IR Wand** into a local, privacy-first smart home controller. Waving a registered wand wakes an on-device `microWakeWord` neural network on an **ESP32-S3** to cast spells (**Lumos**, **Nox**, **Fidelius**, **Addio**, **Oblivio**) with **zero cloud dependencies**.

---

## How Everything Works Together

```text
[MagiQuest IR Wand]
       │  38 kHz IR Pulse (Wand ID)
       ▼
[TSOP4838 IR Receiver] ──► Wakes ESP32-S3 synchronously on the first IR pulse (0 ms lag)
       │
       ▼
[INMP441 I2S Mic] ───────► Streams 16 kHz audio to on-device TensorFlow Lite (microWakeWord)
       │                   (Also streams raw PCM over UDP when Training Mode is active)
       ▼
[ESP32-S3 State Machine] ─► Validates Wand ID against NVS flash registry + 8s wave window
       │                   Fires `esphome.wand_action` event over encrypted ESPHome API
       ▼
[Home Assistant Integration (`custom_components/magiquest_wand`)]
       ├── lumos / nox ─────────► Turns configured lights/switches ON or OFF
       ├── fidelius ────────────► Enters 10s Admin Mode (pulses lights)
       ├── addio / oblivio ─────► Registers or removes the waved Wand ID in NVS flash
       ├── fizzle ──────────────► Flickers lights if an unregistered wand casts a spell
       └── UDP Audio Listener ──► Saves training clips straight to `/media/magiquest_training/`
```

### Spell Reference

| Spell | Requirement | Action |
| :--- | :--- | :--- |
| **Fidelius** | Any wand wave + voice | Starts **10-second Admin Mode** (controlled lights pulse slowly). |
| **Addio** | Wave + voice during Admin Mode | **Registers** that wand's unique ID into ESP32-S3 NVS flash (3 quick blinks). |
| **Oblivio** | Wave + voice during Admin Mode | **Removes** that wand's unique ID from ESP32-S3 NVS flash (3 quick blinks). |
| **Lumos** | Registered wand wave + voice | Turns selected lights/switches **ON** (unregistered wands trigger **fizzle**). |
| **Nox** | Registered wand wave + voice | Turns selected lights/switches **OFF** (unregistered wands trigger **fizzle**). |

---

## Hardware Bill of Materials (BOM) & Wiring

1. **SparkFun Thing Plus - ESP32-S3**
2. **TSOP4838** 38 kHz IR Receiver + `0.1 µF` (`104`) ceramic decoupling capacitor across `Vs` and `GND`
3. **INMP441** Omnidirectional I2S MEMS Microphone + `0.1 µF` (`104`) decoupling capacitor across `VDD` and `GND`
4. **ZVP2106A** P-Channel MOSFET (cuts power to the microphone during overnight deep sleep)
5. **3.7V 2,000 mAh LiPo Battery** (JST-PH 2.0)

| Component | Pin | ESP32-S3 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **TSOP4838 IR** | `OUT` | `GPIO6` | 38 kHz demodulated IR + deep-sleep wake pin |
| **TSOP4838 IR** | `Vs` / `GND` | `3V3` / `GND` | Place `0.1 µF` cap right at sensor pins |
| **ZVP2106A MOSFET** | `Gate` | `GPIO5` | Active-low gate (`switch.mic_power`) |
| **ZVP2106A MOSFET** | `Source` / `Drain` | `3V3` / `INMP441 VDD` | Switches 3.3V power to the microphone |
| **INMP441 Mic** | `WS` (LRCLK) | `GPIO10` | I2S Word Select |
| **INMP441 Mic** | `SCK` (BCLK) | `GPIO11` | I2S Bit Clock |
| **INMP441 Mic** | `SD` (DIN) | `GPIO12` | I2S Data Out -> ESP32 Data In |
| **INMP441 Mic** | `L/R` & `GND` | `GND` | Tied to `GND` for Left channel |

---

## Step 1: Install the Home Assistant Integration

1. Copy `custom_components/magiquest_wand` into your Home Assistant `config/custom_components/` directory (or add this repository as a **Custom Repository** in **HACS** -> **Integration**).
2. Restart Home Assistant.
3. Go to **Settings -> Devices & Services -> + Add Integration**, search for **MagiQuest Magic Wand**, and select the lights or switches you want your wand to control.

---

## Step 2: Configure & Flash the ESPHome Firmware

1. Copy the `esphome/` folder into your ESPHome configuration directory.
2. Rename `esphome/secrets.yaml.example` to `esphome/secrets.yaml` and fill in:
   - Your Wi-Fi SSID/password, API encryption key, and OTA password.
   - Your wand's static IP (`manual_ip_static_ip`) and your Home Assistant server's IP (`udp_target_1_ip`).
   - Your timezone (`timezone_set`) and overnight sleep schedule (`enable_overnight_sleep`: `"true"` for battery power, `"false"` for 24/7 USB power).
3. Compile and flash `esphome/magic-wand-sensor.yaml` via USB for the initial install (subsequent updates work wirelessly over OTA).
4. In Home Assistant, go to **Settings -> Devices & Services -> ESPHome -> Configure** on **Magic Wand Sensor** and check **"Allow the device to perform Home Assistant actions"**.

---

## Step 3: How to Train Custom Voice Models Using Home Assistant

Because room acoustics, background TV/HVAC noise, and individual voices vary, the firmware and Home Assistant integration include a **built-in UDP audio recorder** that saves labeled 16 kHz WAV clips directly to your Home Assistant `/media/magiquest_training/` folder.

### A. Record Room Background Noise (2–3 Minutes)
1. Open **Settings -> Devices & Services -> ESPHome -> Magic Wand Sensor** in Home Assistant.
2. Turn **ON** **`Record Continuous Room Background`**.
3. Walk around the room, wave your wand silently, and let normal household sounds (TV, music, talking, footsteps) play for 2–3 minutes.
4. Turn **OFF** **`Record Continuous Room Background`**.
   - Home Assistant automatically saves `/media/magiquest_training/room_background/room_background_real_001.wav`.

### B. Record Real Wand-Wave + Voice Clips for Each Spell
1. Turn **ON** **`Training Mode (2s per Wave)`** on the **Magic Wand Sensor** device page.
2. Select **`fidelius`** in the **`Training Target Word`** dropdown.
3. Wave your wand at the sensor and clearly speak **"Fidelius"**—each wand wave automatically captures a **2-second** clip and saves it as `/media/magiquest_training/fidelius/fidelius_real_001.wav` (wait ~2.5 seconds between waves).
4. Record **10–15 clips** for **`fidelius`**, then switch **`Training Target Word`** and repeat for:
   - **`addio`** (10–15 clips)
   - **`oblivio`** (10–15 clips)
   - **`lumos`** (10–15 clips)
   - **`nox`** (10–15 clips)
   - **`noise_negatives`** *(optional: wave the wand and say random non-spell words to prevent false triggers)*
5. Turn **OFF** **`Training Mode (2s per Wave)`** when finished to return the sensor to normal spell-casting mode.

### C. Train & Export Updated `.tflite` Models (Docker GPU Trainer)
1. Copy the folders from Home Assistant's `/media/magiquest_training/` into `trainer/training_data/` on a PC with Docker + NVIDIA GPU support:
   ```text
   trainer/training_data/
     ├── room_background/
     ├── fidelius/
     ├── addio/
     ├── oblivio/
     ├── lumos/
     ├── nox/
     └── noise_negatives/
   ```
2. Run the automated trainer (generates synthetic Piper TTS variations + 15x pitch/speed/noise augmentations of your real recordings + cross-spell hard negatives):
   ```bash
   cd trainer
   docker compose run --build trainer
   ```
3. The newly trained `.tflite` and `.json` files are exported automatically to `esphome/models/`.
4. Turn **ON** **`Stay Awake for Updates`** on your **Magic Wand Sensor** in Home Assistant and flash the updated firmware over OTA (`esphome run magic-wand-sensor.yaml`).
