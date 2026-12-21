"""Write an H.264 MP4 with Windows' own encoder (#786, #788): Media Foundation's sink writer.

Nothing to download or bundle: the encoder is part of Windows 10 and 11. Through ctypes, like the
hotkeys, so there is no new package either. Frames go in as BGRX bytes, top row first
(`image.tobytes("raw", "BGRX")` of a Pillow RGB picture), and come out as High profile at the
bitrate asked for. Windows only: `clip_video` opens it, and tests elsewhere use a fake.
"""

import ctypes
import uuid
from ctypes import POINTER, byref, c_int64, c_uint32, c_uint64, c_void_p, c_wchar_p
from pathlib import Path

_MF_VERSION = 0x00020070
_HIGH = 100  # eAVEncH264VProfile_High
_PROGRESSIVE = 2  # MFVideoInterlace_Progressive


def _guid(text: str) -> ctypes.Array:
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


_MAJOR_TYPE = _guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
_SUBTYPE = _guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
_VIDEO = _guid("73646976-0000-0010-8000-00aa00389b71")
_H264 = _guid("34363248-0000-0010-8000-00aa00389b71")
_RGB32 = _guid("00000016-0000-0010-8000-00aa00389b71")
_AVG_BITRATE = _guid("20332624-fb0d-4d9e-bd0d-cbf6786c102e")
_INTERLACE_MODE = _guid("e2724bb8-e676-4806-b4b2-a8d6efb44ccd")
_FRAME_SIZE = _guid("1652c33d-d6b2-4012-b834-72030849a37d")
_FRAME_RATE = _guid("c459a2e8-3d2c-4e44-b132-fee5156c7bb0")
_PIXEL_ASPECT = _guid("c6376a1e-8d0a-4027-be45-6d9a0ad39bb6")
_PROFILE = _guid("ad76a80b-2d5c-4e0b-b375-64e520137036")
_DEFAULT_STRIDE = _guid("644b4e48-1e02-4516-b0eb-c01ca9d49ac6")
_NO_THROTTLING = _guid("08b845d8-2b74-4afe-9d53-be16d2d5ae4f")

# Where each method sits in its COM interface (mfobjects.h, mfreadwrite.h).
_RELEASE = 2
_SET_UINT32, _SET_UINT64, _SET_GUID = 21, 22, 24  # IMFAttributes
_SET_TIME, _SET_DURATION, _ADD_BUFFER = 36, 38, 42  # IMFSample
_LOCK, _UNLOCK, _SET_LENGTH = 3, 4, 6  # IMFMediaBuffer
_ADD_STREAM, _SET_INPUT, _BEGIN, _WRITE, _FINALIZE = 3, 4, 5, 6, 11  # IMFSinkWriter


class EncoderError(OSError):
    """Windows couldn't write the video; says at which step."""


def _call(obj: c_void_p, index: int, step: str, *args) -> None:
    """One COM method by its place in the interface; a failure names the step."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    kinds = [c_void_p] + [_kind(a) for a in args]
    method = ctypes.WINFUNCTYPE(ctypes.c_long, *kinds)(table[index])
    _check(method(obj, *args), step)


def _kind(arg) -> type:
    """Numbers keep their width; everything else (objects, GUIDs, byref) goes as a pointer."""
    if isinstance(arg, (c_uint32, c_uint64, c_int64)):
        return type(arg)
    return c_uint32 if isinstance(arg, int) else c_void_p


def _check(result: int, step: str) -> None:
    if result < 0:
        raise EncoderError(f"{step} failed (0x{result & 0xFFFFFFFF:08x})")


def _release(obj: c_void_p) -> None:
    if obj:
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_uint32, c_void_p)(table[_RELEASE])(obj)


class MfWriter:
    """`with MfWriter(path, 1080, 1920) as video: video.write(frame)` for every frame."""

    def __init__(self, path: Path, width: int, height: int, fps: int = 30,
                 bitrate: int = 8_000_000) -> None:  # fmt: skip
        self._plat = ctypes.WinDLL("mfplat")  # type: ignore[attr-defined]
        self._size, self._count = width * height * 4, 0
        self._each = 10_000_000 // fps  # a frame's length in 100 ns units
        self._writer = c_void_p()
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # type: ignore[attr-defined]
        _check(self._plat.MFStartup(_MF_VERSION, 0), "starting Media Foundation")
        try:
            self._open(Path(path), width, height, fps, bitrate)
        except BaseException:
            self._shut()
            raise

    def _media_type(self, fmt: ctypes.Array, width: int, height: int, fps: int) -> c_void_p:
        kind = c_void_p()
        _check(self._plat.MFCreateMediaType(byref(kind)), "making a media type")
        _call(kind, _SET_GUID, "media type", _MAJOR_TYPE, _VIDEO)
        _call(kind, _SET_GUID, "media type", _SUBTYPE, fmt)
        _call(kind, _SET_UINT32, "media type", _INTERLACE_MODE, _PROGRESSIVE)
        _call(kind, _SET_UINT64, "frame size", _FRAME_SIZE, c_uint64(width << 32 | height))
        _call(kind, _SET_UINT64, "frame rate", _FRAME_RATE, c_uint64(fps << 32 | 1))
        _call(kind, _SET_UINT64, "pixel shape", _PIXEL_ASPECT, c_uint64(1 << 32 | 1))
        return kind

    def _open(self, path: Path, width: int, height: int, fps: int, bitrate: int) -> None:
        options, out, source = c_void_p(), c_void_p(), c_void_p()
        try:
            _check(self._plat.MFCreateAttributes(byref(options), 1), "making the options")
            _call(options, _SET_UINT32, "options", _NO_THROTTLING, 1)  # as fast as it can
            create = ctypes.WinDLL("mfreadwrite").MFCreateSinkWriterFromURL  # type: ignore[attr-defined]
            _check(create(c_wchar_p(str(path)), None, options, byref(self._writer)),
                   "opening the video file")  # fmt: skip
            out = self._media_type(_H264, width, height, fps)
            _call(out, _SET_UINT32, "bitrate", _AVG_BITRATE, bitrate)
            _call(out, _SET_UINT32, "profile", _PROFILE, _HIGH)
            stream = c_uint32()
            _call(self._writer, _ADD_STREAM, "adding the video stream", out, byref(stream))
            source = self._media_type(_RGB32, width, height, fps)
            _call(source, _SET_UINT32, "stride", _DEFAULT_STRIDE, width * 4)  # top row first
            _call(self._writer, _SET_INPUT, "setting the frame format", c_uint32(0), source,
                  c_void_p())  # fmt: skip
            _call(self._writer, _BEGIN, "starting the encoder (H.264 missing?)")
        finally:
            for obj in (options, out, source):
                _release(obj)

    def write(self, frame: bytes) -> None:
        """One frame: width x height x 4 bytes, blue-green-red-spare, top row first."""
        if len(frame) != self._size:
            raise ValueError(f"a frame is {self._size} bytes, got {len(frame)}")
        buffer, sample, data = c_void_p(), c_void_p(), c_void_p()
        try:
            _check(self._plat.MFCreateMemoryBuffer(self._size, byref(buffer)), "making a buffer")
            _call(buffer, _LOCK, "locking the buffer", byref(data), c_void_p(), c_void_p())
            ctypes.memmove(data, frame, self._size)
            _call(buffer, _UNLOCK, "unlocking the buffer")
            _call(buffer, _SET_LENGTH, "sizing the buffer", self._size)
            _check(self._plat.MFCreateSample(byref(sample)), "making a sample")
            _call(sample, _ADD_BUFFER, "filling the sample", buffer)
            _call(sample, _SET_TIME, "timing the frame", c_int64(self._count * self._each))
            _call(sample, _SET_DURATION, "timing the frame", c_int64(self._each))
            _call(self._writer, _WRITE, "writing a frame", c_uint32(0), sample)
            self._count += 1
        finally:
            _release(sample)
            _release(buffer)

    def close(self) -> None:
        """Finish the file. Safe to call twice. Without a frame there is nothing to finish
        (Windows calls that an error), so the file is only let go."""
        if self._writer and not self._count:
            self._shut()
        elif self._writer:
            try:
                _call(self._writer, _FINALIZE, "finishing the video")
            finally:
                self._shut()

    def abandon(self) -> None:
        """Let go of the file without finishing it (after an error)."""
        if self._writer:
            self._shut()

    def _shut(self) -> None:
        _release(self._writer)
        self._writer = c_void_p()
        self._plat.MFShutdown()

    def __enter__(self) -> "MfWriter":
        return self

    def __exit__(self, kind, *_) -> None:
        if kind is None:
            self.close()
        else:
            self.abandon()
