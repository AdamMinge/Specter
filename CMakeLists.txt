# The server library (C++, Qt). The client is Python and built by ./dev, which also calls this.
cmake_minimum_required(VERSION 3.26)

if(CMAKE_HOST_WIN32 AND NOT CMAKE_CXX_COMPILER AND NOT DEFINED ENV{CXX})
  set(CMAKE_CXX_COMPILER cl)  # not another one that happens to be on PATH: the library has to fit the applications
endif()
if(CMAKE_HOST_WIN32 AND CMAKE_CXX_COMPILER STREQUAL "cl" AND NOT DEFINED ENV{INCLUDE})
  message(FATAL_ERROR
    "The environment of the Visual C++ compiler is not set in this terminal. Build with `./dev build`, which sets it, "
    "use `./dev shell` for a terminal that has it, or configure from VS Code.")
endif()

# Which Visual C++ builds, on Windows. CMake itself takes the cl it finds: dev.py and VS Code read these two, from
# CMakeUserPresets.json, to set that up. Here it is only checked that it worked.
set(VISUAL_STUDIO_DIR "" CACHE PATH "The Visual Studio that the applications are built with")
set(WINDOWS_SDK_VERSION "" CACHE STRING "The Windows SDK that the applications are built with")

project(SPECTER VERSION 0.0.1 LANGUAGES CXX)

if(MSVC AND VISUAL_STUDIO_DIR AND NOT VISUAL_STUDIO_DIR STREQUAL "SET ME")
  file(REAL_PATH "${VISUAL_STUDIO_DIR}" wanted)
  file(REAL_PATH "${CMAKE_CXX_COMPILER}" compiler)
  string(TOLOWER "${wanted}" wanted)
  string(TOLOWER "${compiler}" compiler)
  cmake_path(IS_PREFIX wanted "${compiler}" NORMALIZE inside)
  if(NOT inside)
    message(WARNING "The compiler is ${CMAKE_CXX_COMPILER}, which is not in VISUAL_STUDIO_DIR (${VISUAL_STUDIO_DIR}). "
      "The library may not fit your applications. `./dev build` takes the right one.")
  endif()
endif()

if(NOT CMAKE_SYSTEM_NAME MATCHES "^(Windows|Linux)$")
  message(FATAL_ERROR "Specter is for Windows and Linux, not for ${CMAKE_SYSTEM_NAME}.")
endif()

option(SPECTER_BUILD_TESTS "Build the tests, and the application that the client is tried out with" OFF)
option(SPECTER_BUILD_DOCUMENTATION "Build the documentation of the server's sources with Doxygen" OFF)
option(SPECTER_WARNINGS_AS_ERRORS "Stop at a warning of the compiler" OFF)
option(SPECTER_ENABLE_CLANG_TIDY "Analyse the library's sources with clang-tidy while they are compiled" OFF)
option(SPECTER_ENABLE_CPPCHECK "Analyse the library's sources with cppcheck while they are compiled" OFF)
set(SPECTER_SANITIZE "" CACHE STRING "Sanitizers to build with, such as address,undefined (not with Visual C++)")

# The client looks for the library here: build/<preset>/output/<configuration>/bin, on Linux lib.
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/output/$<CONFIG>/bin")
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/output/$<CONFIG>/lib")
set(CMAKE_ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/output/$<CONFIG>/lib")

include(cmake/SpecterTargets.cmake)
include(cmake/SpecterDependencies.cmake)

if(SPECTER_BUILD_TESTS)
  enable_testing()
endif()
add_subdirectory(server)
if(SPECTER_BUILD_TESTS)
  add_subdirectory(tests/application)
endif()

include(cmake/SpecterSummary.cmake)
