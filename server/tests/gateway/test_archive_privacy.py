"""
The raw archive keeps no biometric or credential payloads, is private on disk, and can be cleaned and purged (SEC-B-07).
Everything here runs in pytest's temporary folders, on synthetic payloads; nothing touches a real archive.
"""
import hashlib
import os
import stat
import time

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from empora.db.models import AuditLog, GatewayAuditEvent
from empora.devices.jobs import append_gateway_audit
from empora.gateway.app import Gateway
from empora.gateway.archive import (RawArchive, archive_folder, read_records, redact, safe_serial, scrub_bytes,
                                    serial_folders)
from empora.gateway.config import load_config
from empora.gateway.jsutil import iso_ms, utc_ms
from empora.gateway.store import MemoryStore

from .conftest import SIGNER

#: A synthetic "template": 720 characters of base64 that no real template has.
TEMPLATE = 'U1lOVEhFVElDLVRFU1Q' * 38
NOW = utc_ms(2026, 11, 16, 6)
DAY = 86_400_000


def utc_day(days_ago: int = 0) -> str:
    return iso_ms(int(time.time() * 1000) - days_ago * DAY)[:10]


def rm(label: str, value: str | bytes, hashed: bool = True) -> str:
    """The marker that replaces a value: templates, pictures and blobs keep the first 16 hex digits of their SHA-256."""
    data = value.encode() if isinstance(value, str) else value
    return f'[removed {label} {len(data)}B' + (f' sha256:{hashlib.sha256(data).hexdigest()[:16]}]' if hashed else ']')


T = rm('template', TEMPLATE)


def mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def legacy_record(at: str, kind: str, body: bytes) -> bytes:
    """A record as the archive wrote it before SEC-B-07: the body verbatim."""
    return f'--- {at} {kind} {len(body)}B\n'.encode() + body + b'\n'


HIK_MULTIPART = (
    b'--MIME_boundary\r\nContent-Disposition: form-data; name="event_log"\r\nContent-Type: application/json\r\n\r\n'
    b'{"ipAddress":"10.0.0.5","AccessControllerEvent":{"employeeNoString":"7","cardNo":"12345678","name":"Test"}}\r\n'
    b'--MIME_boundary\r\nContent-Disposition: form-data; name="Picture"; filename="p.jpg"\r\nContent-Type: image/jpeg'
    b'\r\n\r\n\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\r\nmore\x00picture\r\n--MIME_boundary--\r\n')


class TestRedaction:
    def test_template_values_are_removed_and_the_rest_of_each_line_kept(self):
        body = (f'FP PIN=1\tFID=6\tSize=1234\tValid=1\tTMP={TEMPLATE}\n'
                f'FACE PIN=2\tFID=0\tSIZE=99\tVALID=1\tTMP={TEMPLATE}\n'
                f'BIODATA Pin=3\tNo=0\tIndex=0\tValid=1\tDuress=0\tType=9\tMajorVer=5\tMinorVer=8\tFormat=0\tTmp={TEMPLATE}\n')
        out, n = redact('cdata:OPERLOG', body)
        text = out.decode()
        assert n == 3 and TEMPLATE[:16] not in text
        assert T.startswith('[removed template 722B sha256:') and len(T) == 47
        assert text == (f'FP PIN=1\tFID=6\tSize=1234\tValid=1\tTMP={T}\n'
                        f'FACE PIN=2\tFID=0\tSIZE=99\tVALID=1\tTMP={T}\n'
                        f'BIODATA Pin=3\tNo=0\tIndex=0\tValid=1\tDuress=0\tType=9\tMajorVer=5\tMinorVer=8\tFormat=0\tTmp={T}\n')

    def test_user_lines_lose_device_passwords_and_card_numbers_only(self):
        out, n = redact('cdata:OPERLOG', 'USER PIN=7\tName=Test Person\tPri=0\tPasswd=4321\tCard=[0012345]\tGrp=1\tTZ=0\n')
        assert n == 2
        assert out == b'USER PIN=7\tName=Test Person\tPri=0\tPasswd=[removed password 4B]\tCard=[removed card 9B]\tGrp=1\tTZ=0\n'

    def test_attendance_and_operation_lines_are_kept_byte_for_byte(self):
        body = '7\t2026-11-16 10:17:03\t0\t1\t0\t0\t0\r\n8\t2026-11-16 10:18:00\t1\t15\t0\nOPLOG 4\t0\t2026-11-16 10:00:00\t0\t0\t0\t0\n'
        assert redact('cdata:ATTLOG', body) == (body.encode(), 0)
        assert redact('devicecmd', 'ID=12&Return=0&CMD=DATA\n') == (b'ID=12&Return=0&CMD=DATA\n', 0)

    def test_photo_bodies_keep_only_their_text_header(self):
        # The gateway decodes the body as text, so the picture's bytes arrive as replacement characters.
        jpeg = b'\xff\xd8\xff\xe0\x00\x10JFIF\n\x01\x02 face bytes\n'.decode('utf-8', 'replace')
        out, n = redact('fdata:ATTPHOTO', f'PIN=20261116101703-7.jpg\nSN=DEMO-01\nsize=32\nCMD=uploadphoto\n{jpeg}')
        assert n == 1
        assert out.startswith(b'PIN=20261116101703-7.jpg\nSN=DEMO-01\nsize=32\nCMD=uploadphoto\n[removed binary ')
        assert b'face bytes' not in out and b'JFIF' not in out
        # Declared in a single-byte charset, the same bytes arrive as control characters instead.
        tail = bytes(range(0x80, 0xa0)).decode('latin-1') + 'tail'
        out, n = redact('cdata:ATTPHOTO', 'PIN=7.jpg\n' + tail)
        assert out == f'PIN=7.jpg\n{rm("binary", tail)}'.encode() and n == 1
        out, n = redact('fdata:USERPIC', f'USERPIC PIN=7\tFileName=7.jpg\tSize=540\tContent={TEMPLATE}\n')
        assert (out, n) == (f'USERPIC PIN=7\tFileName=7.jpg\tSize=540\tContent={rm("picture", TEMPLATE)}\n'.encode(), 1)

    def test_hikvision_pictures_and_card_numbers_are_removed(self):
        out, n = redact('hikvision', HIK_MULTIPART)
        assert n == 2
        assert b'"cardNo":"[removed card 8B]"' in out and b'"name":"Test"' in out and b'"employeeNoString":"7"' in out
        assert b'JFIF' not in out and b'picture\r\n' not in out
        picture = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\r\nmore\x00picture'          # hashed as the bytes it was
        assert out.endswith(f'Content-Type: image/jpeg\r\n\r\n{rm("picture", picture)}\r\n--MIME_boundary--\r\n'.encode())
        xml = b'<EventNotificationAlert><cardNo>998877</cardNo><name>Test</name></EventNotificationAlert>'
        assert redact('hikvision', xml) == (
            b'<EventNotificationAlert><cardNo>[removed card 6B]</cardNo><name>Test</name></EventNotificationAlert>', 1)
        out, n = redact('hikvision', b'{"faceURL":"http://10.0.0.5/pic/1.jpg","blob":"' + TEMPLATE.encode() + b'"}')
        url = 'http://10.0.0.5/pic/1.jpg'
        assert out == f'{{"faceURL":"{rm("picture", url)}","blob":"{rm("blob", TEMPLATE)}"}}'.encode() and n == 2

    def test_base64_no_field_rule_names_is_removed_too(self):
        wrapped = '\n'.join(TEMPLATE[i:i + 76] for i in range(0, 380, 76))
        out, n = redact('fdata:SOMETHING', f'X=1\tBlob={TEMPLATE}\n{wrapped}\n')
        assert TEMPLATE[:64] not in out.decode()
        assert out.decode().startswith(f'X=1\tBlob={rm("blob", TEMPLATE)}\n{rm("blob", TEMPLATE[:76])}\n')
        assert n == 6

    @pytest.mark.parametrize('kind,body', [
        ('cdata:OPERLOG', f'FP PIN=1\tTMP={TEMPLATE}\nUSER PIN=1\tPasswd=1\tCard=2\n'),
        ('fdata:ATTPHOTO', 'PIN=1.jpg\n\ufffd\ufffd\x00binary'),
        ('hikvision', HIK_MULTIPART),
        ('hikvision', b'\xff\xd8\xff not text at all'),
        ('cdata:ATTLOG', '7\t2026-11-16 10:17:03\t0\t1\t0\n'),
    ])
    def test_redacting_twice_changes_nothing(self, kind, body):
        once, _ = redact(kind, body)
        assert redact(kind, once) == (once, 0)


class TestFolders:
    def test_serials_never_share_a_folder_or_leave_the_archive(self):
        assert len({archive_folder(s) for s in ('A.B', 'A:B', 'A_B', 'A-B', 'AB')}) == 5
        assert archive_folder('DEMO-01') == 'DEMO-01' == safe_serial('DEMO-01')    # common serials keep their folder
        assert archive_folder('A_B') == 'A_5FB' and archive_folder('-x') == '_2Dx'
        for hostile in ('..', '.', '../../etc', 'a/b', 'a\\b', '\x00'):
            folder = archive_folder(hostile)
            assert '.' not in folder and '/' not in folder and '\\' not in folder and folder

    def test_files_and_folders_are_private_whatever_the_umask(self, tmp_path):
        root = tmp_path / 'raw'
        old = os.umask(0)
        try:
            written = RawArchive(str(root)).append('DEMO-01', 'cdata:ATTLOG', '7\t2026-11-16 10:17:03\t0\t1\t0\n', NOW)
        finally:
            os.umask(old)
        assert (mode(root), mode(root / 'DEMO-01'), mode(written)) == (0o700, 0o700, 0o600)

    def test_files_and_folders_from_before_are_tightened_on_the_next_write(self, tmp_path):
        folder = tmp_path / 'DEMO-01'
        folder.mkdir()
        day_file = folder / '2026-11-16.log'
        day_file.write_bytes(b'')
        os.chmod(tmp_path, 0o755)
        os.chmod(folder, 0o755)
        os.chmod(day_file, 0o644)
        RawArchive(str(tmp_path)).append('DEMO-01', 'cdata:ATTLOG', 'x', NOW)
        assert (mode(tmp_path), mode(folder), mode(day_file)) == (0o700, 0o700, 0o600)

    def test_the_header_counts_the_bytes_written_and_the_values_removed(self, tmp_path):
        path = RawArchive(str(tmp_path)).append('DEMO-01', 'fdata:FINGERTMP', f'PIN=1\tTMP={TEMPLATE}\n', NOW)
        data = open(path, 'rb').read()
        body = f'PIN=1\tTMP={T}\n'.encode()
        assert data == f'--- {iso_ms(NOW)} fdata:FINGERTMP {len(body)}B redacted=1\n'.encode() + body + b'\n'
        [r] = list(read_records(data))
        assert (r.kind, r.redacted, r.body) == ('fdata:FINGERTMP', 1, body)

    def test_kinds_cannot_break_the_header(self, tmp_path):
        path = RawArchive(str(tmp_path)).append('DEMO-01', 'cdata:A B\nC', 'x', NOW)
        assert open(path, 'rb').read().split(b'\n')[0].endswith(b' cdata:A_B_C 1B')


class TestGatewayArchive:
    def test_an_uploaded_template_reaches_the_store_but_not_the_archive(self, make_app, tmp_path):
        store = MemoryStore()
        store.add_device('DEMO-01')
        app = make_app(store, archive=RawArchive(str(tmp_path)))
        assert app.post('/iclock/fdata?SN=DEMO-01&table=FINGERTMP', f'PIN=1\tFID=0\tSize=8\tValid=1\tTMP={TEMPLATE}\n').status == 200
        [day_file] = os.listdir(tmp_path / 'DEMO-01')
        content = (tmp_path / 'DEMO-01' / day_file).read_text()
        assert 'fdata:FINGERTMP' in content and f'TMP={T}' in content and TEMPLATE[:16] not in content


def _old_archive(root):
    """A legacy archive: verbatim bodies, umask permissions, a write cut short, and today's file."""
    legacy = root / 'DEMO_01'          # a folder named the old way (safe_serial)
    legacy.mkdir(parents=True)
    attlog = legacy_record('2026-11-10T04:00:00.000Z', 'cdata:ATTLOG', b'7\t2026-11-10 09:45:00\t0\t1\t0\n')
    day = (legacy_record('2026-11-10T04:01:00.000Z', 'fdata:FINGERTMP', f'PIN=7\tFID=0\tTMP={TEMPLATE}\n'.encode())
           + attlog + legacy_record('2026-11-10T04:02:00.000Z', 'hikvision', HIK_MULTIPART)
           + f'--- 2026-11-10T04:03:00.000Z fdata:FACE 9000B\nFACE PIN=8\tTMP={TEMPLATE}\n'.encode())
    (legacy / '2026-11-10.log').write_bytes(day)
    today = legacy / f'{utc_day()}.log'             # the command's "today" is the real one
    today.write_bytes(legacy_record('2026-11-16T04:00:00.000Z', 'fdata:FINGERTMP', f'PIN=9\tTMP={TEMPLATE}\n'.encode()))
    (legacy / 'notes.txt').write_text(TEMPLATE)          # not a day file: never touched
    for p, m in ((root, 0o755), (legacy, 0o755), (legacy / '2026-11-10.log', 0o644), (today, 0o644)):
        os.chmod(p, m)
    return legacy, attlog, today


@pytest.mark.django_db
class TestScrubCommand:
    def test_a_dry_run_reports_and_changes_nothing(self, tmp_path, capsys):
        legacy, _, _ = _old_archive(tmp_path)
        before = (legacy / '2026-11-10.log').read_bytes()
        call_command('raw_archive', 'scrub', '--dir', str(tmp_path))
        out = capsys.readouterr().out
        assert '1 files need cleaning (4 values to remove, 1 damaged stretches checked)' in out
        assert '2 folders and 2 files readable by others' in out and 'Dry run: nothing was changed' in out
        assert (legacy / '2026-11-10.log').read_bytes() == before and mode(legacy / '2026-11-10.log') == 0o644
        assert not GatewayAuditEvent.objects.filter(action='raw_archive.scrub').exists()

    def test_apply_cleans_every_record_keeps_the_rest_and_audits_first(self, tmp_path, capsys):
        legacy, attlog, today = _old_archive(tmp_path)
        call_command('raw_archive', 'scrub', '--dir', str(tmp_path), '--apply')
        data = (legacy / '2026-11-10.log').read_bytes()
        assert TEMPLATE[:16].encode() not in data and b'12345678' not in data and b'JFIF' not in data
        assert attlog in data                                             # attendance kept byte for byte
        records = list(read_records(data))
        assert [r.kind for r in records[:3]] == ['fdata:FINGERTMP', 'cdata:ATTLOG', 'hikvision']
        assert [r.redacted for r in records[:3]] == [1, 0, 2]
        assert isinstance(records[3], bytes) and f'FACE PIN=8\tTMP={T}'.encode() in records[3]
        assert TEMPLATE[:16].encode() in today.read_bytes()                # today's file is the running gateway's
        assert (legacy / 'notes.txt').read_text() == TEMPLATE
        assert (mode(tmp_path), mode(legacy), mode(legacy / '2026-11-10.log'), mode(today)) == (0o700, 0o700, 0o600, 0o600)
        [event] = GatewayAuditEvent.objects.filter(action='raw_archive.scrub')
        assert event.table_name == 'raw_archive' and event.after['changedFiles'] == 1
        assert event.after['removedValues'] == 4 and event.after['skippedToday'] == 1
        assert TEMPLATE[:16] not in str(event.after)
        assert append_gateway_audit() >= 1
        assert AuditLog.objects.filter(action='raw_archive.scrub', table_name='raw_archive').exists()
        capsys.readouterr()
        call_command('raw_archive', 'scrub', '--dir', str(tmp_path), '--apply')
        assert 'Nothing to do.' in capsys.readouterr().out
        call_command('raw_archive', 'scrub', '--dir', str(tmp_path), '--include-today', '--apply')
        assert TEMPLATE[:16].encode() not in today.read_bytes()

    def test_scrubbing_is_idempotent_and_leaves_clean_files_alone(self):
        clean = legacy_record('2026-11-10T04:00:00.000Z', 'cdata:ATTLOG', b'7\t2026-11-10 09:45:00\t0\t1\t0\n')
        assert scrub_bytes(clean) == (clean, {'records': 1, 'redactedRecords': 0, 'removedValues': 0, 'unparsedChunks': 0})
        once, _ = scrub_bytes(clean + legacy_record('2026-11-10T04:01:00.000Z', 'fdata:FP', f'TMP={TEMPLATE}'.encode()))
        assert scrub_bytes(once)[0] == once


def _day_files(root, folder, days):
    (root / folder).mkdir(parents=True, exist_ok=True)
    for d in days:
        (root / folder / f'{d}.log').write_bytes(b'--- x cdata:ATTLOG 1B\nx\n')


@pytest.mark.django_db
class TestPurge:
    def test_a_dry_run_lists_and_deletes_nothing(self, tmp_path, capsys):
        _day_files(tmp_path, 'DEMO-01', [utc_day(40), utc_day(1)])
        call_command('raw_archive', 'purge', '--keep-days', '30', '--dir', str(tmp_path))
        out = capsys.readouterr().out
        assert '1 day files' in out and 'Dry run: nothing was deleted' in out
        assert len(os.listdir(tmp_path / 'DEMO-01')) == 2
        assert not GatewayAuditEvent.objects.filter(action='raw_archive.purge').exists()

    def test_apply_deletes_only_old_day_files_after_queueing_the_audit_entry(self, tmp_path):
        old, recent = utc_day(40), utc_day(1)
        _day_files(tmp_path, 'DEMO-01', [old, recent])
        _day_files(tmp_path, 'GONE_2E1', [old])
        (tmp_path / 'DEMO-01' / 'keep.txt').write_text('not a day file')
        call_command('raw_archive', 'purge', '--keep-days', '30', '--dir', str(tmp_path), '--apply')
        assert sorted(os.listdir(tmp_path / 'DEMO-01')) == sorted([f'{recent}.log', 'keep.txt'])
        assert not (tmp_path / 'GONE_2E1').exists()                      # left empty, so removed
        [event] = GatewayAuditEvent.objects.filter(action='raw_archive.purge')
        assert event.after['files'] == 2 and event.after['keepDays'] == 30
        assert {f['folder'] for f in event.after['folders']} == {'DEMO-01', 'GONE_2E1'}

    def test_one_terminal_is_found_under_both_folder_schemes(self, tmp_path):
        old = utc_day(40)
        _day_files(tmp_path, 'A_B', [old])          # before SEC-B-07, A.B, A:B and A_B all wrote here
        _day_files(tmp_path, 'A_2EB', [old])        # A.B now
        _day_files(tmp_path, 'OTHER', [old])
        assert serial_folders(str(tmp_path), 'A.B') == ['A_2EB', 'A_B']
        assert serial_folders(str(tmp_path), 'DEMO-01') == []
        call_command('raw_archive', 'purge', '--keep-days', '30', '--dir', str(tmp_path), '--serial', 'A.B', '--apply')
        assert sorted(os.listdir(tmp_path)) == ['OTHER']
        [event] = GatewayAuditEvent.objects.filter(action='raw_archive.purge')
        assert {f['folder'] for f in event.after['folders']} == {'A_2EB', 'A_B'}

    def test_purge_needs_a_number_of_days(self, tmp_path):
        with pytest.raises(CommandError, match='--keep-days'):
            call_command('raw_archive', 'purge', '--dir', str(tmp_path))
        with pytest.raises(CommandError, match='--keep-days'):
            call_command('raw_archive', 'purge', '--keep-days', '0', '--dir', str(tmp_path))


class TestAutomaticRetention:
    def _setup(self, root):
        _day_files(root, 'DEMO-01', [iso_ms(NOW - 10 * DAY)[:10], iso_ms(NOW - 2 * DAY)[:10]])

    def test_off_by_default(self, tmp_path):
        self._setup(tmp_path)
        assert load_config({}).GATEWAY_RAW_RETENTION_DAYS == 0
        RawArchive(str(tmp_path), on_purge=lambda s: None).append('DEMO-01', 'cdata:ATTLOG', 'x', NOW)
        assert len(os.listdir(tmp_path / 'DEMO-01')) == 3

    def test_old_day_files_go_once_a_day_after_the_audit_entry(self, tmp_path):
        self._setup(tmp_path)
        seen = []
        a = RawArchive(str(tmp_path), retention_days=5, on_purge=seen.append)
        a.append('DEMO-01', 'cdata:ATTLOG', 'x', NOW)
        assert sorted(os.listdir(tmp_path / 'DEMO-01')) == [f'{iso_ms(NOW - 2 * DAY)[:10]}.log', f'{iso_ms(NOW)[:10]}.log']
        assert len(seen) == 1 and seen[0]['files'] == 1 and seen[0]['keepDays'] == 5 and seen[0]['automatic'] is True
        a.append('DEMO-01', 'cdata:ATTLOG', 'x', NOW + 60_000)
        assert len(seen) == 1

    def test_nothing_is_deleted_when_the_audit_entry_fails(self, tmp_path):
        self._setup(tmp_path)

        def broken(summary):
            raise RuntimeError('database down')
        assert RawArchive(str(tmp_path), retention_days=5, on_purge=broken).append('DEMO-01', 'cdata:ATTLOG', 'x', NOW)
        assert RawArchive(str(tmp_path), retention_days=5).append('DEMO-01', 'cdata:ATTLOG', 'x', NOW)
        assert len(os.listdir(tmp_path / 'DEMO-01')) == 3

    def test_the_gateway_audits_through_its_store(self, tmp_path):
        self._setup(tmp_path)
        store = MemoryStore()
        gw = Gateway(store=store, signer=SIGNER, archive=RawArchive(str(tmp_path), retention_days=5))
        gw.archive.append('DEMO-01', 'cdata:ATTLOG', 'x', NOW)
        [(action, table, after)] = store.audit_events
        assert (action, table, after['files']) == ('raw_archive.purge', 'raw_archive', 1)

    def test_the_setting_is_a_number_of_days(self):
        assert load_config({'GATEWAY_RAW_RETENTION_DAYS': '90'}).GATEWAY_RAW_RETENTION_DAYS == 90
        assert load_config({'GATEWAY_RAW_RETENTION_DAYS': ''}).GATEWAY_RAW_RETENTION_DAYS == 0
        with pytest.raises(ValueError, match='GATEWAY_RAW_RETENTION_DAYS'):
            load_config({'GATEWAY_RAW_RETENTION_DAYS': '-1'})


@pytest.mark.parametrize('key', ['fingerPrintData', 'payload'])
def test_a_long_json_template_with_escaped_slashes_leaves_nothing_behind(key):
    """SEC-B-24 (Phase 7 live gateway retest): a JSON value over 4,096 characters escaped the field rule, and every `\\/`
    cut the base64 rule's run short, so about 63 % of a template stayed in the archive. Checked under a template field
    and under a field no rule names (the base64 rule alone)."""
    import base64
    import json
    template = base64.b64encode(os.urandom(6000)).decode()          # 8,000 characters, about 125 of them slashes
    body = json.dumps({'eventType': 'enroll', key: template}).replace('/', '\\/')
    out, n = redact('hikvision', body.encode())
    text = out.decode()
    assert n >= 1
    fragments = [f for f in template.split('/') if len(f) >= 12]
    assert fragments and not [f for f in fragments if f in text]
    assert redact('hikvision', out) == (out, 0)                       # idempotent
