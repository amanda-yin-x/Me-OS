"""Synthetic local-command fixtures; no downloads or real model in pytest."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import time
import wave

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker


def wav_bytes(seconds=0.25):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(16000)
        audio.writeframes(b'\x00\x00' * int(16000 * seconds))
    return buffer.getvalue()


@pytest.fixture
def audio_setup(tmp_path, monkeypatch):
    from app.models import Base
    from app.services import transcription
    from app.config import settings
    engine = create_engine('sqlite:///' + str(tmp_path / 'audio.db'))
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text('CREATE VIRTUAL TABLE item_fts USING fts5(id UNINDEXED,title,body)'))
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(transcription, 'SessionLocal', sessions)
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(settings, 'hosted', False)
    model = tmp_path / 'synthetic-model.pt'; model.write_bytes(b'SYNTHETIC TEST CHECKPOINT, NOT A MODEL')
    config = {'engine': 'whisper', 'model': model, 'executable': Path('/synthetic/whisper'),
              'ffmpeg': Path('/synthetic/ffmpeg'), 'timeout': 30, 'max_seconds': 10}
    monkeypatch.setattr(transcription, 'configuration', lambda: config)
    yield sessions, config, tmp_path
    engine.dispose()


def attachment(sessions, directory):
    from app.services.core import create_item, create_record
    data = wav_bytes()
    file = directory / 'audio.wav'; file.write_bytes(data)
    with sessions.begin() as s:
        item = create_item(s, {'original_text': 'SYNTHETIC original note; no task', 'allow_empty': True})
        audio = create_record(s, 'attachment', {'item_id': item.id, 'path': 'audio.wav', 'filename': 'audio.wav',
            'mime': 'audio/wav', 'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)})
        return item.id, audio.id, data


def claimed(sessions, attachment_id):
    from app.services.transcription import request_transcription
    from app.models import Job
    with sessions.begin() as s:
        request = request_transcription(s, attachment_id, 'en')
        job = s.get(Job, request['job_id'])
        job.state = 'running'; job.lease_token = 'synthetic-owner'; job.attempts = 1; job.lease_until = time.time() + 60
        s.flush()
        return {c.name: getattr(job, c.name) for c in Job.__table__.columns}


def fake_cli(commands):
    def run(arguments, timeout):
        arguments = [str(x) for x in arguments]; commands.append(arguments)
        if arguments[0].endswith('ffmpeg'):
            Path(arguments[-1]).write_bytes(wav_bytes())
        else:
            output = Path(arguments[arguments.index('--output_dir') + 1])
            (output / 'audio.json').write_text(json.dumps({'text': 'SYNTHETIC do not apply; 15 minutes.', 'language': 'en'}))
    return run


def test_unverified_transcript_separate_and_explicit_correction(audio_setup, monkeypatch):
    from app.services import transcription
    from app.models import Record, Job
    sessions, config, directory = audio_setup
    item_id, audio_id, original = attachment(sessions, directory)
    job = claimed(sessions, audio_id)
    commands = []
    monkeypatch.setattr(transcription, '_run', fake_cli(commands))
    transcription.execute(job)
    transcription.execute(job)
    with sessions.begin() as s:
        transcripts = s.scalars(select(Record).where(Record.type == 'transcript')).all()
        assert len(transcripts) == 1 and transcripts[0].data['state'] == 'unverified'
        assert s.get(Job, job['id']).state == 'succeeded'
        assert 'corrected_text' not in s.get(Record, item_id).data
        assert s.get(Record, item_id).data['original_text'] == 'SYNTHETIC original note; no task'
        assert (directory / 'audio.wav').read_bytes() == original
        repeated = transcription.request_transcription(s, audio_id, 'en')
        assert repeated['job_id'] == job['id']
        confirmation = transcription.confirm(s, transcripts[0].id, 'SYNTHETIC corrected: do not apply; 15 minutes.', revision=1)
        assert confirmation['item']['corrected_text'].startswith('SYNTHETIC corrected')
        assert confirmation['item']['original_text'] == 'SYNTHETIC original note; no task'
        assert confirmation['transcript']['text'] == 'SYNTHETIC do not apply; 15 minutes.'
        source = s.get(Record, confirmation['source_version_id'])
        assert source.data['coverage'] == 'user_correction'
    assert len(commands) == 2
    assert commands[0][commands[0].index('-protocol_whitelist') + 1] == 'file,pipe'
    assert commands[0][commands[0].index('-f') + 1] == 'wav'
    assert commands[1][commands[1].index('--model') + 1] == str(config['model'])
    assert commands[1][commands[1].index('--task') + 1] == 'transcribe'
    assert commands[1][commands[1].index('--temperature_increment_on_fallback') + 1] == 'None'


def test_unsafe_path_symlink_changed_hash_and_oversize_rejected(audio_setup):
    from app.services import transcription
    from app.models import Record
    sessions, config, directory = audio_setup
    _, audio_id, raw = attachment(sessions, directory)
    with sessions.begin() as s:
        audio = s.get(Record, audio_id)
        for path in ('../audio.wav', '/tmp/audio.wav', 'folder\\audio.wav'):
            audio.data = {**audio.data, 'path': path}
            with pytest.raises(transcription.TranscriptionError, match='safe local'):
                transcription.request_transcription(s, audio_id)
        (directory / 'link.wav').symlink_to(directory / 'audio.wav')
        audio.data = {**audio.data, 'path': 'link.wav'}
        with pytest.raises(transcription.TranscriptionError, match='Symlink'):
            transcription.request_transcription(s, audio_id)
        audio.data = {**audio.data, 'path': 'audio.wav', 'sha256': '0' * 64}
        with pytest.raises(transcription.TranscriptionError, match='checksum'):
            transcription.request_transcription(s, audio_id)
        audio.data = {**audio.data, 'sha256': hashlib.sha256(raw).hexdigest()}
        with (directory / 'audio.wav').open('wb') as f:
            f.truncate(transcription.MAX_FILE + 1)
        with pytest.raises(transcription.TranscriptionError, match='25 MiB'):
            transcription.request_transcription(s, audio_id)


def test_stale_job_cannot_commit_and_timeout_preserves_audio(audio_setup, monkeypatch):
    from app.services import transcription
    from app.models import Record, Job
    sessions, config, directory = audio_setup
    _, audio_id, original = attachment(sessions, directory)
    job = claimed(sessions, audio_id)
    def stale(*args):
        with sessions.begin() as s:
            s.get(Job, job['id']).lease_token = 'new-owner'
        return {'text': 'SYNTHETIC stale output', 'metadata': {}}
    monkeypatch.setattr(transcription, 'transcribe_local', stale)
    transcription.execute(job)
    with sessions.begin() as s:
        assert not s.scalar(select(Record.id).where(Record.type == 'transcript'))
        assert s.get(Job, job['id']).lease_token == 'new-owner'
        s.get(Job, job['id']).lease_token = 'synthetic-owner'
    def timeout(*args):
        raise transcription.TranscriptionError('SYNTHETIC timeout', retryable=True)
    monkeypatch.setattr(transcription, 'transcribe_local', timeout)
    transcription.execute(job)
    with sessions() as s:
        assert s.get(Job, job['id']).state == 'retry_wait'
        assert not s.scalar(select(Record.id).where(Record.type == 'transcript'))
    assert (directory / 'audio.wav').read_bytes() == original


def test_model_change_after_opt_in_is_not_silent(audio_setup, monkeypatch):
    from app.services import transcription
    from app.models import Job
    sessions, config, directory = audio_setup
    _, audio_id, _ = attachment(sessions, directory)
    job = claimed(sessions, audio_id)
    config['model'].write_bytes(b'SYNTHETIC changed model')
    monkeypatch.setattr(transcription, 'transcribe_local', lambda *a: pytest.fail('Changed configuration must not run'))
    transcription.execute(job)
    with sessions() as s:
        assert s.get(Job, job['id']).state == 'failed'
        assert 'configuration changed' in s.get(Job, job['id']).error


def test_missing_model_and_hosted_never_download(monkeypatch, tmp_path):
    from app.services import transcription
    from app.config import settings
    monkeypatch.setattr(settings, 'hosted', True)
    with pytest.raises(transcription.TranscriptionError, match='hosted'):
        transcription.configuration()
    monkeypatch.setattr(settings, 'hosted', False)
    monkeypatch.setattr(settings, 'transcription_engine', 'whisper')
    monkeypatch.setattr(settings, 'whisper_model_path', str(tmp_path / 'missing.pt'))
    with pytest.raises(transcription.TranscriptionError, match='no download'):
        transcription.configuration()


def test_confirmation_requires_literal_true_and_nonblank_text():
    from app.services.transcription import ConfirmInput, TranscribeInput
    from pydantic import ValidationError
    for value in (False, 1, 'yes'):
        with pytest.raises(ValidationError):
            ConfirmInput(text='Synthetic', confirmed=value)
    with pytest.raises(ValidationError):
        ConfirmInput(text='  ', confirmed=True)
    with pytest.raises(ValidationError):
        TranscribeInput(language='en --model remote')


def test_incomplete_existing_checkpoint_is_reported_before_processing(monkeypatch, tmp_path):
    from app.services import transcription
    from app.config import settings
    partial = tmp_path / 'incomplete.pt'; partial.write_bytes(b'PK\x03\x04 incomplete synthetic checkpoint')
    monkeypatch.setattr(settings, 'hosted', False)
    monkeypatch.setattr(settings, 'transcription_engine', 'whisper')
    monkeypatch.setattr(settings, 'whisper_model_path', str(partial))
    result = transcription.status()
    assert result['available'] is False and 'incomplete or invalid' in result['reason']
    assert partial.read_bytes() == b'PK\x03\x04 incomplete synthetic checkpoint'


def test_whisper_cpp_result_contract_uses_explicit_model(audio_setup, monkeypatch):
    from app.services import transcription
    sessions, config, directory = audio_setup
    model = directory / 'synthetic-model.bin'; model.write_bytes(b'SYNTHETIC GGML fixture')
    config.update(engine='whisper_cpp', model=model, executable=Path('/synthetic/whisper-cli'))
    commands = []
    def fake_cpp(arguments, timeout):
        args = [str(a) for a in arguments]; commands.append(args)
        if args[0].endswith('ffmpeg'):
            Path(args[-1]).write_bytes(wav_bytes())
        else:
            output = Path(args[args.index('-of') + 1] + '.json')
            output.write_text(json.dumps({'result': {'language': 'zh'}, 'transcription': [{'text': 'SYNTHETIC 不要申请。'}, {'text': '15 分钟。'}]}))
    monkeypatch.setattr(transcription, '_run', fake_cpp)
    result = transcription.transcribe_local(wav_bytes(), '.wav', 'zh', config)
    assert result['text'] == 'SYNTHETIC 不要申请。15 分钟。'
    assert result['metadata']['model'] == model.name
    assert commands[1][commands[1].index('-m') + 1] == str(model)
    assert commands[1][commands[1].index('-l') + 1] == 'zh'


def test_overlong_audio_rejected_before_inference(audio_setup, monkeypatch):
    from app.services import transcription
    sessions, config, directory = audio_setup
    called = []
    def converted_too_long(arguments, timeout):
        called.append([str(x) for x in arguments])
        assert str(arguments[0]).endswith('ffmpeg'), 'Overlong audio must not invoke a model'
        Path(arguments[-1]).write_bytes(wav_bytes(11))
    monkeypatch.setattr(transcription, '_run', converted_too_long)
    with pytest.raises(transcription.TranscriptionError, match='no longer than 10 seconds'):
        transcription.transcribe_local(wav_bytes(), '.wav', 'en', config)
    assert len(called) == 1
