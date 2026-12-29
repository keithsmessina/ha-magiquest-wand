FROM tensorflow/tensorflow:2.16.1-gpu
RUN apt-get update && apt-get install -y git ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir piper-tts audiomentations scipy soundfile pyyaml tqdm
RUN git clone https://github.com /opt/microWakeWord && pip install -e /opt/microWakeWord
WORKDIR /workspace
COPY train_spells.py /workspace/train_spells.py
ENTRYPOINT ["python3", "/workspace/train_spells.py"]
