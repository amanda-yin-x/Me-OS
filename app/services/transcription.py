"""Explicit, local-only audio transcription; originals are never rewritten.

No model downloader is invoked. A validated existing checkpoint path is passed
literally to the installed CLI. macOS subprocesses additionally deny network.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
import zipfile
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, begin_write
from app.models import Record, Job, utcnow
from app.services.core import get_record, create_record, update_record, record_dict, enqueue, add_source

MAX_FILE = 25 * 1024 * 1024
FORMATS = {'.wav': 'wav', '.aiff': 'aiff', '.aif': 'aiff', '.mp3': 'mp3', '.m4a': 'mov',
           '.aac': 'aac', '.ogg': 'ogg', '.mp4': 'mov', '.mov': 'mov', '.flac': 'flac'}
NOTICE = 'Unverified automatic transcript. Check names, numbers, dates and negation against the original recording before confirming.'


class TranscriptionError(ValueError):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


def _option(name, default=''):
    return getattr(settings, name.lower(), os.environ.get(name, default))


def _binary(value, default):
    candidate = str(value or shutil.which(default) or '')
    if not candidate:
        raise TranscriptionError(f'Local {default} executable is not configured')
    path = Path(candidate).expanduser().resolve()
    if not path.is_file() or not os.access(path, os.X_OK):
        raise TranscriptionError(f'Local {default} executable is unavailable')
    return path


def configuration():
    if settings.hosted:
        raise TranscriptionError('Audio transcription is available only on the local Mac; hosted execution is disabled')
    engine = str(_option('TRANSCRIPTION_ENGINE', 'disabled'))
    if engine == 'disabled':
        raise TranscriptionError('Local transcription is disabled; configure an existing model before opting in')
    if engine not in ('whisper', 'whisper_cpp'):
        raise TranscriptionError('Unsupported local transcription engine')
    model_text = str(_option('WHISPER_MODEL_PATH'))
    if not model_text:
        raise TranscriptionError('Set WHISPER_MODEL_PATH to an existing local checkpoint; no model will be downloaded')
    model = Path(model_text).expanduser().resolve()
    if not model.is_file() or not model.stat().st_size:
        raise TranscriptionError('The configured local model file is missing; no download was attempted')
    if model.suffix.lower() not in (('.pt',) if engine == 'whisper' else ('.bin',)):
        raise TranscriptionError('Use a local .pt checkpoint for whisper or .bin model for whisper.cpp')
    if engine == 'whisper' and not zipfile.is_zipfile(model):
        raise TranscriptionError('The local Whisper checkpoint is incomplete or invalid; select a complete local checkpoint. No download was attempted')
    executable = _binary(_option('WHISPER_BINARY'), 'whisper' if engine == 'whisper' else 'whisper-cli')
    converter = _binary(_option('FFMPEG_BINARY'), 'ffmpeg')
    timeout = int(_option('TRANSCRIPTION_TIMEOUT', 180))
    max_seconds = int(_option('TRANSCRIPTION_MAX_SECONDS', 180))
    if not 15 <= timeout <= 300 or not 1 <= max_seconds <= 600:
        raise TranscriptionError('Transcription timeout must be 15–300 seconds and audio limit 1–600 seconds')
    return {'engine': engine, 'model': model, 'executable': executable, 'ffmpeg': converter,
            'timeout': timeout, 'max_seconds': max_seconds}


def status():
    try:
        config = configuration()
        return {'configured': True, 'available': True, 'engine': config['engine'], 'model': config['model'].name,
                'max_seconds': config['max_seconds'], 'reason': None, 'notice': NOTICE}
    except (TranscriptionError, ValueError) as exc:
        return {'configured': False, 'available': False, 'engine': str(_option('TRANSCRIPTION_ENGINE', 'disabled')),
                'model': None, 'reason': str(exc), 'notice': NOTICE}


def _read_audio(attachment):
    relative = str(attachment.data.get('path', ''))
    if not relative or '\\' in relative or '\x00' in relative or Path(relative).is_absolute() or any(part in ('.', '..', '') for part in relative.split('/')):
        raise TranscriptionError('Attachment path is not a safe local file')
    root = Path(settings.data_dir).resolve()
    candidate = root
    for part in Path(relative).parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise TranscriptionError('Symlink audio files are not accepted')
    resolved = candidate.resolve()
    if root not in resolved.parents or not resolved.is_file():
        raise TranscriptionError('Original audio is not available as a local file')
    suffix = Path(attachment.data.get('filename') or relative).suffix.lower()
    if suffix not in FORMATS:
        raise TranscriptionError('This attachment is not a supported audio/video file')
    size = resolved.stat().st_size
    if size == 0 or size > MAX_FILE:
        raise TranscriptionError('Audio must be nonempty and no larger than 25 MiB')
    if attachment.data.get('size') is not None and attachment.data['size'] != size:
        raise TranscriptionError('Original audio size differs from the saved record')
    with resolved.open('rb') as stream:
        data = stream.read(MAX_FILE + 1)
    if len(data) != size or resolved.stat().st_size != size:
        raise TranscriptionError('Original audio changed while it was being read')
    digest = hashlib.sha256(data).hexdigest()
    if digest != attachment.data.get('sha256'):
        raise TranscriptionError('Original audio checksum does not match the saved record')
    return data, suffix, digest


def _run(arguments, timeout):
    sandbox = Path('/usr/bin/sandbox-exec')
    command = [str(arg) for arg in arguments]
    if sys.platform == 'darwin' and sandbox.is_file():
        command = [str(sandbox), '-p', '(version 1)(allow default)(deny network*)', *command]
    environment = {**os.environ, 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                   'TOKENIZERS_PARALLELISM': 'false', 'OMP_NUM_THREADS': '4'}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout, check=False, shell=False, env=environment)
    except subprocess.TimeoutExpired as exc:
        raise TranscriptionError('Local audio processing timed out; original recording is unchanged', retryable=True) from exc
    except OSError as exc:
        raise TranscriptionError('Local audio executable could not be started') from exc
    if result.returncode != 0:
        # CLI output can contain recognized private speech; never put it in logs.
        raise TranscriptionError('Local audio processing failed; check the format, checkpoint and executable. Original recording is unchanged')


@lru_cache(maxsize=4)
def _model_digest(path, size, modified_ns):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def transcribe_local(data, suffix, language=None, config=None):
    config = config or configuration()
    model = config['model']
    before = model.stat()
    model_hash = _model_digest(str(model), before.st_size, before.st_mtime_ns)
    with tempfile.TemporaryDirectory(prefix='meos-audio-') as temporary:
        folder = Path(temporary)
        original = folder / ('input' + suffix)
        converted = folder / 'audio.wav'
        original.write_bytes(data)
        # Force a real media demuxer; a renamed HLS/concat playlist cannot request
        # arbitrary files or URLs. Only local file/pipe protocols are available.
        _run([config['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
              '-protocol_whitelist', 'file,pipe', '-f', FORMATS[suffix], '-i', original,
              '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-t', str(config['max_seconds'] + 1),
              '-c:a', 'pcm_s16le', '-f', 'wav', converted], timeout=30)
        try:
            with wave.open(str(converted), 'rb') as audio:
                duration = audio.getnframes() / audio.getframerate()
                if audio.getframerate() != 16000 or audio.getnchannels() != 1:
                    raise TranscriptionError('Converted audio has an unexpected format')
        except (wave.Error, OSError, ZeroDivisionError) as exc:
            raise TranscriptionError('Converted audio could not be validated') from exc
        if duration <= 0 or duration > config['max_seconds']:
            raise TranscriptionError(f'Use a recording no longer than {config["max_seconds"]} seconds; the original was not truncated or changed')
        output = folder / 'result'
        output.mkdir()
        if config['engine'] == 'whisper':
            arguments = [config['executable'], converted, '--model', model, '--model_dir', output,
                         '--device', 'cpu', '--task', 'transcribe', '--output_format', 'json',
                         '--output_dir', output, '--fp16', 'False', '--verbose', 'False', '--threads', '4',
                         '--temperature', '0', '--temperature_increment_on_fallback', 'None',
                         '--condition_on_previous_text', 'False']
            if language:
                arguments += ['--language', language]
            result_file = output / 'audio.json'
        else:
            arguments = [config['executable'], '-m', model, '-f', converted, '-oj', '-of', output / 'audio',
                         '-l', language or 'auto']
            result_file = output / 'audio.json'
        _run(arguments, timeout=config['timeout'])
        if not result_file.is_file() or result_file.stat().st_size > 2 * 1024 * 1024:
            raise TranscriptionError('Local transcriber did not produce a bounded JSON result')
        try:
            result = json.loads(result_file.read_text())
        except (ValueError, UnicodeDecodeError) as exc:
            raise TranscriptionError('Local transcriber returned invalid JSON') from exc
        if config['engine'] == 'whisper':
            transcript = result.get('text')
            recognized_language = result.get('language')
        else:
            transcript = ''.join(segment.get('text', '') for segment in result.get('transcription', []) if isinstance(segment, dict))
            recognized_language = (result.get('result') or {}).get('language')
        if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 100000:
            raise TranscriptionError('No usable speech was recognized; the original recording remains available')
        after = model.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise TranscriptionError('The model changed during transcription; retry after configuration is stable')
        return {'text': transcript, 'language': recognized_language or language or 'unknown',
                'notice': NOTICE, 'duration_seconds': duration, 'metadata': {
                    'engine': config['engine'], 'model': model.name, 'model_sha256': model_hash,
                    'model_size': before.st_size, 'binary': config['executable'].name,
                    'generated_at': utcnow(), 'mode': 'existing_local_checkpoint', 'downloaded': False,
                    'network_sandbox': sys.platform == 'darwin' and Path('/usr/bin/sandbox-exec').is_file()}}


def _model_identity(config):
    state = config['model'].stat()
    return hashlib.sha256(f'{config["engine"]}:{config["model"]}:{state.st_size}:{state.st_mtime_ns}'.encode()).hexdigest()


def request_transcription(s, attachment_id, language=None):
    config = configuration()
    attachment = get_record(s, attachment_id, 'attachment')
    _, _, digest = _read_audio(attachment)
    # Config changes deliberately get a new job identity; replay of the same
    # request returns the existing output instead of another costly inference.
    identity = _model_identity(config)
    key = f'transcribe:{attachment_id}:{digest}:{language or "auto"}:{identity}:v1'
    job = enqueue(s, 'transcribe', {'attachment_id': attachment_id, 'language': language,
        'input_hash': digest, 'engine': config['engine'], 'model_identity': identity}, key)
    return {'job_id': job.id, 'state': job.state, 'attachment_id': attachment_id}


def execute(job):
    with SessionLocal.begin() as s:
        begin_write(s)
        current = s.get(Job, job['id'])
        if current is None or current.state != 'running' or current.lease_token != job['lease_token']:
            return
        attachment = get_record(s, job['payload']['attachment_id'], 'attachment')
        item_id = attachment.data['item_id']
    try:
        config = configuration()
        if config['engine'] != job['payload']['engine'] or _model_identity(config) != job['payload']['model_identity']:
            raise TranscriptionError('Model configuration changed; request a new transcription explicitly')
        data, suffix, digest = _read_audio(attachment)
        if digest != job['payload']['input_hash']:
            raise TranscriptionError('Audio no longer matches the requested transcription')
        with SessionLocal.begin() as s:
            begin_write(s)
            current = s.get(Job, job['id'])
            if current.lease_token != job['lease_token']:
                return
            current.lease_until = time.time() + config['timeout'] + 90
        result = transcribe_local(data, suffix, job['payload'].get('language'), config)
        _read_audio(attachment)
    except Exception as exc:
        message = str(exc) if isinstance(exc, TranscriptionError) else 'Local transcription failed; original recording is unchanged'
        with SessionLocal.begin() as s:
            begin_write(s)
            current = s.get(Job, job['id'])
            if current is None or current.state != 'running' or current.lease_token != job['lease_token']:
                return
            current.state = 'retry_wait' if getattr(exc, 'retryable', False) and current.attempts < settings.job_max_attempts else 'failed'
            current.error = message; current.next_run_at = time.time() + min(300, 5 * 2 ** current.attempts)
            current.lease_until = None; current.lease_token = None; current.updated_at = utcnow()
        return
    with SessionLocal.begin() as s:
        begin_write(s)
        current = s.get(Job, job['id'])
        if current is None or current.state != 'running' or current.lease_token != job['lease_token']:
            return
        create_record(s, 'transcript', {**result, 'attachment_id': attachment.id, 'item_id': item_id,
            'text': result['text'], 'state': 'unverified', 'input_hash': digest, 'job_id': current.id, 'revision': 1})
        current.state = 'succeeded'; current.error = None; current.lease_until = None; current.lease_token = None; current.updated_at = utcnow()


def confirm(s, transcript_id, text, revision=None):
    transcript = get_record(s, transcript_id, 'transcript')
    if revision is not None and revision != transcript.data.get('revision', 1):
        raise ValueError('Transcript revision conflict; reload before confirming')
    item = get_record(s, transcript.data['item_id'], 'item')
    if transcript.data.get('state') == 'confirmed' and transcript.data.get('confirmed_text') == text:
        return {'transcript': record_dict(transcript), 'item': record_dict(item), 'source_version_id': transcript.data['source_version_id']}
    source = add_source(s, item.id, text, 'user_correction', item.data.get('original_url') or None)
    update_record(s, item, {'corrected_text': text})
    update_record(s, transcript, {'state': 'confirmed', 'confirmed_text': text, 'confirmed_at': utcnow(),
                                  'source_version_id': source.id})
    return {'transcript': record_dict(transcript), 'item': record_dict(item), 'source_version_id': source.id}


class TranscribeInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    language: str | None = None

    @field_validator('language')
    @classmethod
    def language_code(cls, value):
        if value is not None and not re.fullmatch(r'[a-z]{2,3}', value):
            raise ValueError('Use a lowercase language code such as en or zh, or omit it for auto detection')
        return value


class ConfirmInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    text: str = Field(min_length=1, max_length=100000)
    confirmed: StrictBool
    revision: int | None = Field(default=None, ge=1)

    @field_validator('confirmed')
    @classmethod
    def confirmation(cls, value):
        if value is not True:
            raise ValueError('Explicit confirmation is required after reviewing the original recording')
        return value

    @field_validator('text')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Confirmed transcript cannot be blank')
        return value


def router(db):
    api = APIRouter(tags=['local transcription'])

    @api.post('/api/attachments/{attachment_id}/transcribe')
    def transcribe(attachment_id: str, data: TranscribeInput, s=Depends(db, scope='function')):
        return request_transcription(s, attachment_id, data.language)

    @api.get('/api/attachments/{attachment_id}/transcription')
    def inspect(attachment_id: str, s=Depends(db, scope='function')):
        get_record(s, attachment_id, 'attachment')
        transcripts = [record_dict(r) for r in s.scalars(select(Record).where(Record.type == 'transcript')).all()
                       if r.data.get('attachment_id') == attachment_id]
        jobs = [{column.name: getattr(j, column.name) for column in Job.__table__.columns if column.name != 'lease_token'}
                for j in s.scalars(select(Job).where(Job.kind == 'transcribe')).all() if j.payload.get('attachment_id') == attachment_id]
        return {**status(), 'transcripts': transcripts, 'jobs': jobs}

    @api.patch('/api/transcripts/{transcript_id}/confirm')
    def approve(transcript_id: str, data: ConfirmInput, s=Depends(db, scope='function')):
        return confirm(s, transcript_id, data.text, data.revision)

    return api
