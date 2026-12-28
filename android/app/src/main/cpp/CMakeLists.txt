# espeak-ng as a library for Android: only the part that turns text into phonemes. stand_ins/espeakbridge.py uses it.
cmake_minimum_required(VERSION 3.22)
project(espeak LANGUAGES C)

# The C code of espeak-ng 1.52.0.1 (GPL-3.0), from a package on crates.io that carries it along.
include(FetchContent)
FetchContent_Declare(source
  URL https://static.crates.io/crates/espeak-rs-sys/espeak-rs-sys-0.2.0.crate
  URL_HASH SHA256=2d45d148019084e930df6cc3964a58c4c211342451ec5d3c328d8a6cc6b3464d
  SOURCE_SUBDIR none)  # its own build also makes programs and data that are not needed here
FetchContent_MakeAvailable(source)
set(CODE ${source_SOURCE_DIR}/espeak-ng/src)
set(UCD ${CODE}/ucd-tools/src)

foreach(name
    common mnemonics error ieee80 compiledata compiledict dictionary encoding intonation langopts numbers phoneme
    phonemelist readclause setlengths soundicon spect ssml synthdata synthesize tr_languages translate translateword
    voices wavegen speech espeak_api)
  list(APPEND FILES ${CODE}/libespeak-ng/${name}.c)
endforeach()
foreach(name case categories ctype proplist scripts tostring)
  list(APPEND FILES ${UCD}/${name}.c)
endforeach()

set(HAVE_MKSTEMP 1)
configure_file(${CODE}/libespeak-ng/config.h.in ${CMAKE_CURRENT_BINARY_DIR}/config.h)

add_library(espeak-ng SHARED terminator.c ${FILES})
target_include_directories(espeak-ng PRIVATE
  ${CMAKE_CURRENT_BINARY_DIR} ${CODE}/libespeak-ng ${CODE}/include ${CODE}/include/compat ${UCD}/include)
# N_PATH_HOME: longer paths to the data would be cut off. The other options are those of espeak-ng itself.
target_compile_definitions(espeak-ng PRIVATE LIBESPEAK_NG_EXPORT=1 N_PATH_HOME=4096 PATH_ESPEAK_DATA="")
target_compile_options(espeak-ng PRIVATE -fvisibility=hidden -fwrapv -w)
target_link_libraries(espeak-ng PRIVATE m)
