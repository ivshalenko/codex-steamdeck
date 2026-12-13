#!/usr/bin/env python3
"""Word error rate over a folder of NAME.wav + NAME.txt pairs. Offline; downloads nothing.

  measure-speech.py FOLDER --vosk models/vosk-model-small-ru-0.22
  measure-speech.py FOLDER --faster-whisper models/faster-whisper-small --language ru
  measure-speech.py FOLDER --whisper-cpp ggml-model.bin --language ru

Add --titles FILE (one game name per line) to also score with name correction,
and --denoise to run the recorder's noise filter first. Numbers only describe the
recordings given: synthetic speech says little about a real microphone.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_extras


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path)
    engine = parser.add_mutually_exclusive_group(required=True)
    engine.add_argument('--vosk', type=Path, help='Vosk model folder')
    engine.add_argument('--faster-whisper', type=Path, help='faster-whisper model folder')
    engine.add_argument('--whisper-cpp', type=Path, help='ggml model file for whisper-cli')
    parser.add_argument('--language', default='ru')
    parser.add_argument('--titles', type=Path)
    parser.add_argument('--denoise', action='store_true')
    args = parser.parse_args()

    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        parser.error('ffmpeg is required')
    filters = voice_extras.noise_filter_args(args.denoise, ffmpeg)
    if args.denoise and not filters:
        parser.error('This ffmpeg has no highpass/afftdn filter')
    model = args.vosk or args.faster_whisper or args.whisper_cpp
    if not model.exists():
        parser.error('Model not found: ' + str(model))
    pairs = [(wav, wav.with_suffix('.txt')) for wav in sorted(args.folder.glob('*.wav')) if wav.with_suffix('.txt').is_file()]
    if not pairs:
        parser.error('No wav + txt pairs in ' + str(args.folder))
    titles = [line.strip() for line in args.titles.read_text().splitlines() if line.strip()] if args.titles else []

    if args.vosk:
        from vosk import Model, KaldiRecognizer, SetLogLevel
        SetLogLevel(-1)
        loaded = Model(str(model))

        def recognise(path):
            recognizer = KaldiRecognizer(loaded, 16000)
            parts = []
            with wave.open(str(path), 'rb') as audio:
                for block in iter(lambda: audio.readframes(2000), b''):
                    if recognizer.AcceptWaveform(block):
                        parts.append(json.loads(recognizer.Result()).get('text', ''))
            parts.append(json.loads(recognizer.FinalResult()).get('text', ''))
            return ' '.join(filter(None, parts))
    elif args.faster_whisper:
        import speech_accuracy
        loaded = speech_accuracy.load_model(str(model))
        if titles:
            base = speech_accuracy.vocabulary_prompt()
            speech_accuracy.vocabulary_prompt = lambda: voice_extras.whisper_prompt(titles, base)

        def recognise(path):
            return speech_accuracy.transcribe(loaded, str(path), args.language)
    else:
        cli = shutil.which('whisper-cli')
        if not cli:
            parser.error('whisper-cli is not installed')
        prompt = ['--prompt', voice_extras.whisper_prompt(titles)] if titles else []

        def recognise(path):
            result = subprocess.run([cli, '-m', str(model), '-f', str(path), '-l', args.language, '-nt', '-np', '-t', '4', *prompt],
                                    capture_output=True, text=True, timeout=600, check=True)
            return ' '.join(result.stdout.split())

    totals = {'plain': [0, 0]}
    if titles:
        totals['corrected'] = [0, 0]
    with tempfile.TemporaryDirectory(prefix='deck-ai-wer-') as directory:
        for wav, text in pairs:
            prepared = os.path.join(directory, 'input.wav')
            subprocess.run([ffmpeg, '-nostdin', '-y', '-loglevel', 'error', '-i', str(wav), *filters, '-ac', '1', '-ar', '16000',
                            '-c:a', 'pcm_s16le', prepared], check=True, timeout=120)
            reference = text.read_text(encoding='utf-8')
            outputs = {'plain': recognise(prepared)}
            if titles:
                outputs['corrected'] = voice_extras.correct_game_names(outputs['plain'], titles)
            for name, output in outputs.items():
                errors, words = voice_extras.word_errors(reference, output)
                totals[name][0] += errors
                totals[name][1] += words
                print(f'{wav.name}\t{name}\t{errors}/{words}\t{output}')
    for name, (errors, words) in totals.items():
        print(f'WER {name}: {100 * errors / max(words, 1):.1f}% ({errors} errors / {words} words, {len(pairs)} files)')


if __name__ == '__main__':
    main()
