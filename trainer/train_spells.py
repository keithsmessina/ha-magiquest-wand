import os
import glob
import json
import shutil
import subprocess
import urllib.request
import numpy as np
import soundfile as sf
from scipy.signal import resample
from audiomentations import Compose, AddGaussianNoise, TimeStretch, PitchShift, Gain

DATA_DIR = "/workspace/training_data"
WORK_DIR = "/workspace/work"
OUT_DIR = "/workspace/output_models"
VOICE_DIR = "/workspace/voices"

SPELLS = {
    "fidelius": {
        "phrases": ["fidelius", "fih-deel-ee-us", "fidel-ee-us"],
        "cutoff": 0.78,
        "steps": 4000,
    },
    "addio": {
        "phrases": ["addio", "ah-dee-oh", "adio"],
        "cutoff": 0.70,
        "steps": 4000,
    },
    "oblivio": {
        "phrases": ["oblivio", "oh-bliv-ee-oh", "obliv-ee-oh"],
        "cutoff": 0.82,
        "steps": 4000,
    },
    "lumos": {
        "phrases": ["lumos", "loo-mohs", "loomos"],
        "cutoff": 0.70,
        "steps": 4000,
    },
    "nox": {
        "phrases": ["nox", "knocks", "nocks"],
        "cutoff": 0.55,
        "steps": 4000,
    },
}

AUGMENTER = Compose([
    AddGaussianNoise(min_amplitude=0.001, max_amplitude=0.012, p=0.6),
    TimeStretch(min_rate=0.88, max_rate=1.14, p=0.6),
    PitchShift(min_semitones=-3.0, max_semitones=3.0, p=0.6),
    Gain(min_gain_db=-6.0, max_gain_db=6.0, p=0.5),
])

def ensure_piper_voice() -> str:
    os.makedirs(VOICE_DIR, exist_ok=True)
    onnx_path = os.path.join(VOICE_DIR, "en_US-lessac-medium.onnx")
    json_path = onnx_path + ".json"
    base_url = "https://huggingface.co"
    if not os.path.exists(onnx_path):
        print("Downloading Piper TTS voice model (en_US-lessac-medium)...")
        urllib.request.urlretrieve(f"{base_url}/en_US-lessac-medium.onnx", onnx_path)
        urllib.request.urlretrieve(f"{base_url}/en_US-lessac-medium.onnx.json", json_path)
    return onnx_path

def load_16k_mono(wav_path: str) -> np.ndarray:
    audio, sr = sf.read(wav_path, dtype="float32")
    if audio.ndim > 1:
        audio = np.mean(audio, axis=1)
    if sr != 16000:
        num_samples = int(len(audio) * 16000 / sr)
        audio = resample(audio, num_samples)
    return audio.astype(np.float32)

def slice_background_recordings() -> str:
    bg_dir = os.path.join(DATA_DIR, "room_background")
    neg_dir = os.path.join(WORK_DIR, "sliced_negatives")
    os.makedirs(neg_dir, exist_ok=True)
    if not os.path.exists(bg_dir):
        return neg_dir
    idx = 1
    for wav_path in glob.glob(os.path.join(bg_dir, "*.wav")):
        audio = load_16k_mono(wav_path)
        chunk_len = 16000 * 2
        for start in range(0, len(audio) - chunk_len, chunk_len):
            out_path = os.path.join(neg_dir, f"bg_slice_{idx:05d}.wav")
            sf.write(out_path, audio[start:start + chunk_len], 16000, subtype="PCM_16")
            idx += 1
    print(f"[1/4] Sliced {idx - 1} 2-second negative clips from room_background/.")
    return neg_dir

def generate_spell_positives(voice_model: str) -> dict[str, str]:
    pos_dirs = {}
    for spell, cfg in SPELLS.items():
        s_dir = os.path.join(WORK_DIR, "positives", spell)
        os.makedirs(s_dir, exist_ok=True)
        pos_dirs[spell] = s_dir

        clip_idx = 1
        for phrase in cfg["phrases"]:
            raw_tts = os.path.join(WORK_DIR, f"tmp_{spell}.wav")
            subprocess.run(
                ["piper", "--model", voice_model, "--output_file", raw_tts],
                input=phrase.encode("utf-8"),
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            base_audio = load_16k_mono(raw_tts)
            for _ in range(50):
                aug = AUGMENTER(samples=base_audio, sample_rate=16000)
                sf.write(
                    os.path.join(s_dir, f"tts_{spell}_{clip_idx:04d}.wav"),
                    aug,
                    16000,
                    subtype="PCM_16",
                )
                clip_idx += 1

        real_dir = os.path.join(DATA_DIR, spell)
        real_wavs = glob.glob(os.path.join(real_dir, "*.wav")) if os.path.exists(real_dir) else []
        for r_wav in real_wavs:
            r_audio = load_16k_mono(r_wav)
            sf.write(
                os.path.join(s_dir, f"real_{spell}_{clip_idx:04d}.wav"),
                r_audio,
                16000,
                subtype="PCM_16",
            )
            clip_idx += 1
            for _ in range(14):
                aug = AUGMENTER(samples=r_audio, sample_rate=16000)
                sf.write(
                    os.path.join(s_dir, f"real_aug_{spell}_{clip_idx:04d}.wav"),
                    aug,
                    16000,
                    subtype="PCM_16",
                )
                clip_idx += 1

        print(f"[2/4] Prepared {clip_idx - 1} positive clips for '{spell}' ({len(real_wavs)} real hardware WAVs).")
    return pos_dirs

def build_cross_negatives_and_train(pos_dirs: dict[str, str], sliced_bg_dir: str) -> None:
    noise_neg_dir = os.path.join(DATA_DIR, "noise_negatives")

    for target_spell, cfg in SPELLS.items():
        print(f"
=== [3/4] Training & Exporting '{target_spell}' ===")
        spell_work = os.path.join(WORK_DIR, f"train_{target_spell}")
        hard_neg_dir = os.path.join(spell_work, "hard_negatives")
        os.makedirs(hard_neg_dir, exist_ok=True)

        neg_idx = 1
        for other_spell, other_dir in pos_dirs.items():
            if other_spell == target_spell:
                continue
            for wav_file in glob.glob(os.path.join(other_dir, "*.wav"))[:120]:
                shutil.copy(wav_file, os.path.join(hard_neg_dir, f"cross_{other_spell}_{neg_idx:04d}.wav"))
                neg_idx += 1

        for extra_dir in (noise_neg_dir, sliced_bg_dir):
            if os.path.exists(extra_dir):
                for wav_file in glob.glob(os.path.join(extra_dir, "*.wav")):
                    shutil.copy(wav_file, os.path.join(hard_neg_dir, f"room_{neg_idx:05d}.wav"))
                    neg_idx += 1

        pos_feat_dir = os.path.join(spell_work, "pos_features")
        neg_feat_dir = os.path.join(spell_work, "neg_features")
        model_out_dir = os.path.join(spell_work, "trained_model")

        subprocess.run([
            "python3", "-m", "microwakeword.feature_generation",
            "--input_dir", pos_dirs[target_spell],
            "--output_dir", pos_feat_dir,
            "--slide_frames", "10",
        ], check=True)

        subprocess.run([
            "python3", "-m", "microwakeword.feature_generation",
            "--input_dir", hard_neg_dir,
            "--output_dir", neg_feat_dir,
            "--slide_frames", "10",
        ], check=True)

        train_cfg = {
            "window_step_ms": 10,
            "train_dir": model_out_dir,
            "features": [
                {
                    "features_dir": pos_feat_dir,
                    "sampling_weight": 2.0,
                    "penalty_weight": 1.0,
                    "truth": True,
                    "truncation_strategy": "truncate_start",
                    "type": "mmap",
                },
                {
                    "features_dir": neg_feat_dir,
                    "sampling_weight": 1.5,
                    "penalty_weight": 1.5,
                    "truth": False,
                    "truncation_strategy": "random",
                    "type": "mmap",
                },
            ],
            "training_steps": [cfg["steps"]],
            "learning_rates": [0.001],
            "batch_size": 128,
            "time_mask_max_size": [5],
            "time_mask_count": [2],
            "freq_mask_max_size": [5],
            "freq_mask_count": [2],
            "eval_step_interval": 500,
            "clip_duration_ms": 1500,
            "target_minimization": 0.9,
            "minimization_metric": "ambient_false_positives_per_hour",
            "maximization_metric": "average_viable_recall",
        }
        cfg_path = os.path.join(spell_work, "train_config.yaml")
        with open(cfg_path, "w") as f:
            import yaml
            yaml.safe_dump(train_cfg, f)

        subprocess.run([
            "python3", "-m", "microwakeword.model_train_eval",
            "--training_config", cfg_path,
            "--train", "1",
            "--restore_checkpoint", "0",
            "--test_tf_nonstreaming", "0",
            "--test_tflite_nonstreaming", "0",
            "--test_tflite_streaming", "0",
            "--test_tflite_streaming_quantized", "1",
            "--use_weights", "best_weights",
            "mixednet",
            "--pointwise_filters", "64,64,64,64",
            "--repeat_in_block", "1,1,1,1",
            "--mixconv_kernel_sizes", "[5],[7,11],[9,15],[23]",
            "--residual_connection", "0,0,0,0",
            "--first_conv_filters", "32",
            "--first_conv_kernel_size", "5",
            "--stride", "3",
        ], check=True)

        tflite_src = os.path.join(model_out_dir, "tflite_stream_state_internal_quant", "stream_state_internal_quant.tflite")
        tflite_dst = os.path.join(OUT_DIR, f"{target_spell}.tflite")
        json_dst = os.path.join(OUT_DIR, f"{target_spell}.json")
        shutil.copy(tflite_src, tflite_dst)

        manifest = {
            "type": "micro",
            "wake_word": target_spell,
            "author": "MagiQuest Community Trainer",
            "website": "https://github.com",
            "model": f"{target_spell}.tflite",
            "trained_languages": ["en"],
            "version": 2,
            "micro": {
                "probability_cutoff": cfg["cutoff"],
                "sliding_window_size": 5,
                "feature_step_size": 10,
                "tensor_arena_size": 30000,
                "minimum_esphome_version": "2024.7.0",
            },
        }
        with open(json_dst, "w") as jf:
            json.dump(manifest, jf, indent=2)
        print(f"[4/4] Exported {target_spell}.tflite + {target_spell}.json -> {OUT_DIR}")

if __name__ == "__main__":
    os.makedirs(WORK_DIR, exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    voice = ensure_piper_voice()
    bg_slices = slice_background_recordings()
    positives = generate_spell_positives(voice)
    build_cross_negatives_and_train(positives, bg_slices)
    print("
[DONE] All 5 custom spell models exported to esphome/models/!")
