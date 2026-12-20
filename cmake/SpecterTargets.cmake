# What all targets of Specter have in common.
include_guard(GLOBAL)

function(specter_target_defaults target)
  target_compile_features(${target} PRIVATE cxx_std_20)
  # Nothing leaves the library that is not marked with LIB_SPECTER_API. So it is on Windows anyway, and a forgotten mark is
  # found on Linux too.
  set_target_properties(${target} PROPERTIES
    CXX_EXTENSIONS OFF
    CXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN ON
    POSITION_INDEPENDENT_CODE ON)
  if(WIN32)
    # windows.h comes in with gRPC: without its macros min and max
    target_compile_definitions(${target} PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
  endif()
  if(MSVC)
    # What Qt asks for, also for targets without Qt; /bigobj for the templates of gRPC in Debug.
    target_compile_options(${target} PRIVATE /utf-8 /permissive- /Zc:__cplusplus /bigobj)
  endif()
  if(SPECTER_SANITIZE AND NOT MSVC)
    # Undefined behaviour is only printed otherwise, and the test passes.
    target_compile_options(
      ${target} PRIVATE -fsanitize=${SPECTER_SANITIZE} -fno-sanitize-recover=all -fno-omit-frame-pointer)
    target_link_options(${target} PRIVATE -fsanitize=${SPECTER_SANITIZE})
  endif()
endfunction()

# For Specter's own sources, not for generated ones.
function(specter_target_warnings target)
  target_compile_options(${target} PRIVATE
    $<IF:$<CXX_COMPILER_ID:MSVC>,/W3,-Wall;-Wextra>
    $<$<BOOL:${SPECTER_WARNINGS_AS_ERRORS}>:$<IF:$<CXX_COMPILER_ID:MSVC>,/WX,-Werror>>
    # GCC finds these in Qt's headers when it optimises, where there are none.
    $<$<CXX_COMPILER_ID:GNU>:-Wno-maybe-uninitialized>)
endfunction()

# The properties of the target are set: the variables CMAKE_CXX_CLANG_TIDY and CMAKE_CXX_CPPCHECK would also count for the
# generated protocol code.
function(specter_target_analyzers target)
  if(SPECTER_ENABLE_CLANG_TIDY)
    find_program(SPECTER_CLANG_TIDY clang-tidy REQUIRED)
    set_target_properties(${target} PROPERTIES
      CXX_CLANG_TIDY "${SPECTER_CLANG_TIDY};-extra-arg=-Wno-unknown-warning-option")
  endif()
  if(SPECTER_ENABLE_CPPCHECK)
    find_program(SPECTER_CPPCHECK cppcheck REQUIRED)
    set_target_properties(${target} PROPERTIES
      CXX_CPPCHECK "${SPECTER_CPPCHECK};--suppress=missingInclude;--enable=all;--inline-suppr;--inconclusive;--force")
  endif()
endfunction()
