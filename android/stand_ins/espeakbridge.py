"""espeak-ng for the phone. Does what the compiled module of the same name in piper-tts does.

android/prepare.py puts this into piper_tts. The build compiles the same version of espeak-ng for Android.
"""

import ctypes
import os

_END_OF_SENTENCE = 0x00080000
_MARKS = {  # how espeak-ng describes the end of a clause: a pause, a melody and a type
    0x00080028: ".",
    0x00082028: "?",
    0x0008302D: "!",
    0x00041014: ",",
    0x0004001E: ":",
    0x0004101E: ";",
}
_AUTO, _IPA, _SYNCHRONOUS = 0, 2, 2  # espeakCHARS_AUTO, espeakPHONEMES_IPA, AUDIO_OUTPUT_SYNCHRONOUS

_library = ctypes.CDLL(os.getenv("ESPEAK_LIBRARY", "libespeak-ng.so"))
_library.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
_library.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
_to_phonemes = _library.espeak_TextToPhonemesWithTerminator
_to_phonemes.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
_to_phonemes.restype = ctypes.c_char_p
_data = None


def initialize(data_dir: str) -> None:
    global _data
    if _data == data_dir:  # a second start would free tables that are in use
        return
    if _library.espeak_Initialize(_SYNCHRONOUS, 0, data_dir.encode(), 0) < 0:
        raise RuntimeError("Failed to initialize espeak-ng")
    _data = data_dir


def set_voice(voice: str) -> None:
    if _library.espeak_SetVoiceByName(voice.encode()) != 0:
        raise RuntimeError(f"Failed to set voice: {voice}")


def get_phonemes(text: str) -> list[tuple[str, str, bool]]:
    buffer = ctypes.create_string_buffer(text.encode())  # must stay alive while espeak-ng reads it
    rest, end, clauses = ctypes.c_void_p(ctypes.addressof(buffer)), ctypes.c_int(), []
    while rest:
        phonemes = _to_phonemes(ctypes.byref(rest), _AUTO, _IPA, ctypes.byref(end)).decode()
        kind = end.value & 0x000FFFFF
        clauses.append((phonemes, _MARKS.get(kind, ""), bool(kind & _END_OF_SENTENCE)))
    return clauses
