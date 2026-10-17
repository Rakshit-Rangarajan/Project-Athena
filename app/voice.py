"""Explicit foreground local speech. No microphone is opened at import or app startup."""
from pathlib import Path
from app.mcp_config import decode_json

def capture(seconds,model_path,wake=''):
    if not 1<=seconds<=600 or not Path(model_path).is_dir():raise ValueError('Choose 1–600 seconds and an existing local Vosk model directory.')
    import sounddevice
    import vosk
    model=vosk.Model(str(model_path));recognizer=vosk.KaldiRecognizer(model,16000)
    chunks=[]
    with sounddevice.RawInputStream(samplerate=16000,blocksize=16000,dtype='int16',channels=1) as stream:
        for _ in range(seconds):
            data,overflow=stream.read(16000)
            if overflow:raise ValueError('Microphone overflow; recording stopped without importing partial audio.')
            if recognizer.AcceptWaveform(bytes(data)):chunks.append(decode_json(recognizer.Result()).get('text',''))
    chunks.append(decode_json(recognizer.FinalResult()).get('text',''))
    transcript=' '.join(chunks).strip()
    if wake:
        keyword=wake.casefold().strip()
        index=transcript.casefold().find(keyword)
        return transcript[index+len(keyword):].strip() if index>=0 else ''
    return transcript

def speak(text):
    if not isinstance(text,str) or not 1<=len(text)<=10000:raise ValueError('Choose 1–10000 text characters.')
    import pyttsx3
    engine=pyttsx3.init()
    try:
        engine.say(text);engine.runAndWait()
    finally:engine.stop()
