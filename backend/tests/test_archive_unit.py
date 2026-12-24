"""Unit tests for safe ZIP validation, extraction, and Dockerfile checks."""

from __future__ import annotations

import stat
import zipfile
from pathlib import Path

import pytest

from app.domain.exceptions import InvalidSourceArchiveError
from app.modules.builds.archive import (
    ArchiveLimits,
    _normalize_member_path,
    extract_source_archive,
    normalize_dockerfile_path,
    sanitize_filename,
)


def _write_zip(
    zip_path: Path,
    entries: list[tuple[str, bytes, int | None, int | None]],
) -> Path:
    """Write a ZIP archive with optional Unix external_attr and flag_bits."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content, mode, flag_bits in entries:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if mode is not None:
                info.external_attr = mode << 16
            if flag_bits is not None:
                info.flag_bits |= flag_bits
            zf.writestr(info, content)
    return zip_path


def _write_zip_with_raw_header_patch(
    zip_path: Path,
    placeholder_name: str,
    replacement_bytes: bytes | None = None,
    set_encrypted_flag: bool = False,
) -> Path:
    """Create a valid ZIP and patch raw header bytes to simulate crafted archives."""
    _write_zip(zip_path, [(placeholder_name, b"FROM alpine:3.20\n", None, None)])
    data = bytearray(zip_path.read_bytes())
    if set_encrypted_flag:
        # Local file header flag_bits sit at offset 6 (2 bytes little-endian).
        data[6] |= 0x01
        # Central directory entry flag_bits sit at offset 8 from "PK\x01\x02".
        cd_offset = data.find(b"PK\x01\x02")
        assert cd_offset != -1
        data[cd_offset + 8] |= 0x01
    if replacement_bytes is not None:
        needle = placeholder_name.encode("utf-8")
        assert len(needle) == len(replacement_bytes)
        data = bytearray(bytes(data).replace(needle, replacement_bytes))
    zip_path.write_bytes(bytes(data))
    return zip_path


def test_extracts_valid_root_dockerfile_and_cleans_workspace(tmp_path: Path) -> None:
    archive = _write_zip(
        tmp_path / "app.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("app/main.py", b"print('ok')\n", None, None),
        ],
    )

    workspace_ref: Path | None = None
    with extract_source_archive(archive) as extracted:
        workspace_ref = extracted.workspace_dir
        assert extracted.context_dir == extracted.workspace_dir
        assert extracted.dockerfile_rel_path == "Dockerfile"
        assert extracted.file_count == 2
        assert (extracted.context_dir / "Dockerfile").is_file()
        assert (extracted.context_dir / "app" / "main.py").is_file()

    assert workspace_ref is not None
    assert not workspace_ref.exists()


def test_extracts_single_nested_top_level_directory(tmp_path: Path) -> None:
    archive = _write_zip(
        tmp_path / "repo.zip",
        [
            ("my-app-main/Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("my-app-main/index.js", b"console.log('hi');\n", None, None),
        ],
    )

    with extract_source_archive(archive) as extracted:
        assert extracted.context_dir.name == "my-app-main"
        assert extracted.dockerfile_rel_path == "Dockerfile"
        assert (extracted.context_dir / "index.js").is_file()


def test_rejects_non_zip_and_empty_archives(tmp_path: Path) -> None:
    not_a_zip = tmp_path / "fake.zip"
    not_a_zip.write_bytes(b"definitely not a zip file")
    with pytest.raises(InvalidSourceArchiveError):
        with extract_source_archive(not_a_zip):
            pass

    empty_zip = _write_zip(tmp_path / "empty.zip", [])
    with pytest.raises(InvalidSourceArchiveError, match="empty"):
        with extract_source_archive(empty_zip):
            pass


def test_rejects_missing_empty_and_directory_dockerfile(tmp_path: Path) -> None:
    no_df = _write_zip(tmp_path / "no-df.zip", [("README.md", b"hi", None, None)])
    with pytest.raises(InvalidSourceArchiveError, match="Dockerfile"):
        with extract_source_archive(no_df):
            pass

    empty_df = _write_zip(tmp_path / "empty-df.zip", [("Dockerfile", b"", None, None)])
    with pytest.raises(InvalidSourceArchiveError, match="empty"):
        with extract_source_archive(empty_df):
            pass

    dir_df = _write_zip(
        tmp_path / "dir-df.zip",
        [("Dockerfile/", b"", None, None), ("app.py", b"x = 1", None, None)],
    )
    with pytest.raises(InvalidSourceArchiveError, match="regular file"):
        with extract_source_archive(dir_df):
            pass


@pytest.mark.parametrize(
    "bad_entry",
    [
        "../evil.txt",
        "subdir/../../evil.txt",
        "/etc/passwd",
        "C:\\Windows\\system32\\evil.dll",
        "C:/Windows/evil.txt",
        "\\\\server\\share\\evil.txt",
        "a\\..\\b.txt",
    ],
)
def test_rejects_malicious_archive_paths(tmp_path: Path, bad_entry: str) -> None:
    archive = _write_zip(
        tmp_path / "malicious.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            (bad_entry, b"pwned", None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError):
        with extract_source_archive(archive):
            pass


def test_rejects_nul_byte_in_archive_path() -> None:
    # Python's zipfile reader truncates NUL bytes while parsing headers, so test
    # the path validator directly as defense-in-depth.
    with pytest.raises(InvalidSourceArchiveError, match="invalid path"):
        _normalize_member_path("safe/\x00evil.txt")


def test_rejects_symlink_and_special_file_entries(tmp_path: Path) -> None:
    symlink_zip = _write_zip(
        tmp_path / "symlink.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("escape", b"/etc/passwd", stat.S_IFLNK | 0o777, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="unsupported file type"):
        with extract_source_archive(symlink_zip):
            pass

    fifo_zip = _write_zip(
        tmp_path / "fifo.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("pipe", b"", stat.S_IFIFO | 0o644, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="unsupported file type"):
        with extract_source_archive(fifo_zip):
            pass


def test_rejects_encrypted_entries_and_duplicate_paths(tmp_path: Path) -> None:
    encrypted_zip = _write_zip_with_raw_header_patch(
        tmp_path / "enc.zip",
        "Dockerfile",
        set_encrypted_flag=True,
    )
    with pytest.raises(InvalidSourceArchiveError, match="encrypted"):
        with extract_source_archive(encrypted_zip):
            pass

    dup_zip = _write_zip(
        tmp_path / "dup.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("./Dockerfile", b"FROM scratch\n", None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="duplicate"):
        with extract_source_archive(dup_zip):
            pass


def test_enforces_file_count_and_extracted_size_limits(tmp_path: Path) -> None:
    many_zip = _write_zip(
        tmp_path / "many.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("a.txt", b"a", None, None),
            ("b.txt", b"b", None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="too many entries"):
        with extract_source_archive(many_zip, limits=ArchiveLimits(max_files=2)):
            pass

    big_zip = _write_zip(
        tmp_path / "big.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("data.bin", b"x" * 2048, None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="extracted size"):
        with extract_source_archive(
            big_zip, limits=ArchiveLimits(max_extracted_bytes=1024)
        ):
            pass


def test_enforces_compression_ratio_zip_bomb_protection(tmp_path: Path) -> None:
    bomb_zip = _write_zip(
        tmp_path / "bomb.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("zeros.bin", b"\x00" * (2 * 1024 * 1024), None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="compression ratio"):
        with extract_source_archive(
            bomb_zip, limits=ArchiveLimits(max_compression_ratio=50)
        ):
            pass


def test_cleans_workspace_even_when_caller_raises(tmp_path: Path) -> None:
    archive = _write_zip(
        tmp_path / "app.zip",
        [("Dockerfile", b"FROM alpine:3.20\n", None, None)],
    )
    workspace_ref: Path | None = None
    with pytest.raises(RuntimeError, match="boom"):
        with extract_source_archive(archive) as extracted:
            workspace_ref = extracted.workspace_dir
            raise RuntimeError("boom")
    assert workspace_ref is not None
    assert not workspace_ref.exists()


@pytest.mark.parametrize(
    "bad_df",
    ["../Dockerfile", "/Dockerfile", "C:\\Dockerfile", "sub/../Dockerfile", "   "],
)
def test_normalize_dockerfile_path_rejects_invalid_values(bad_df: str) -> None:
    with pytest.raises(InvalidSourceArchiveError):
        normalize_dockerfile_path(bad_df)


def test_sanitize_filename_strips_directories_and_control_chars() -> None:
    assert sanitize_filename("../../evil/my app.zip") == "my_app.zip"
    assert sanitize_filename("C:\\temp\\demo.zip") == "demo.zip"
    assert sanitize_filename(None) == "source.zip"


def test_rejects_case_insensitive_duplicate_and_file_dir_collisions(
    tmp_path: Path,
) -> None:
    case_dup = _write_zip(
        tmp_path / "case.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("dockerfile", b"FROM scratch\n", None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="duplicate"):
        with extract_source_archive(case_dup):
            pass

    collision = _write_zip(
        tmp_path / "collision.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("app", b"file-not-dir", None, None),
            ("app/main.py", b"print('hi')", None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="collides"):
        with extract_source_archive(collision):
            pass


def test_enforces_overall_archive_compression_ratio(tmp_path: Path) -> None:
    multi_bomb = _write_zip(
        tmp_path / "multi-bomb.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("z1.bin", b"\x00" * (600 * 1024), None, None),
            ("z2.bin", b"\x00" * (600 * 1024), None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="overall compression ratio"):
        with extract_source_archive(
            multi_bomb, limits=ArchiveLimits(max_compression_ratio=50)
        ):
            pass


def test_archive_defaults_align_to_25mb_upload_and_100mb_extracted() -> None:
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    assert settings.build_max_upload_bytes == 25_000_000
    assert settings.build_max_extracted_bytes == 100_000_000
    assert settings.log_stream_max_bytes == 5 * 1024 * 1024
    assert ArchiveLimits().max_extracted_bytes == 100_000_000
    assert ArchiveLimits().max_depth == 20


def test_rejects_excessive_nesting_depth(tmp_path: Path) -> None:
    deep_path = "/".join(["d"] * 21) + "/file.txt"
    archive = _write_zip(
        tmp_path / "deep.zip",
        [("Dockerfile", b"FROM alpine:3.20\n", None, None), (deep_path, b"hi", None, None)],
    )
    with pytest.raises(InvalidSourceArchiveError, match="nesting depth"):
        with extract_source_archive(archive):
            pass


def test_rejects_nested_zip_by_extension_and_magic_bytes(tmp_path: Path) -> None:
    inner_zip = _write_zip(
        tmp_path / "inner.zip", [("a.txt", b"x", None, None)]
    ).read_bytes()

    by_ext = _write_zip(
        tmp_path / "nested-ext.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("bundle.zip", b"not-even-zip", None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="nested ZIP"):
        with extract_source_archive(by_ext):
            pass

    by_magic = _write_zip(
        tmp_path / "nested-magic.zip",
        [
            ("Dockerfile", b"FROM alpine:3.20\n", None, None),
            ("payload.bin", inner_zip, None, None),
        ],
    )
    with pytest.raises(InvalidSourceArchiveError, match="nested ZIP"):
        with extract_source_archive(by_magic):
            pass


def test_rejects_corrupted_crc_zip_entry(tmp_path: Path) -> None:
    archive_path = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("Dockerfile", b"FROM alpine:3.20\n")
        zf.writestr("main.py", b"print('hello world')\n")
    data = bytearray(archive_path.read_bytes())
    idx = data.rfind(b"hello world")
    assert idx != -1
    data[idx] ^= 0xFF
    archive_path.write_bytes(bytes(data))
    with pytest.raises(InvalidSourceArchiveError, match="Failed to extract|not a valid ZIP"):
        with extract_source_archive(archive_path):
            pass
