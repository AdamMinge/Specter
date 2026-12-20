# What was found, and which applications the library will fit: for whoever reads CMake's output, and as a file for ./dev.
include_guard(GLOBAL)

if(MSVC)
  string(REGEX MATCH "^[0-9]+\\.[0-9]+" compiler "${CMAKE_CXX_COMPILER_VERSION}")
  set(compiler "Visual C++ ${compiler}")
else()
  set(compiler "${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}")
endif()
set(fits "applications with Qt ${Qt6_VERSION_MAJOR}.${Qt6_VERSION_MINOR} or newer")
if(WIN32)  # the runtime of the two has to be the same there
  string(APPEND fits " that are built as ${CMAKE_BUILD_TYPE} with ${compiler}")
endif()
if(DEPS_DIR)
  set(grpc "${DEPS_DIR}")
else()
  set(grpc "of the system")
endif()
if(SPECTER_BUILD_TESTS)
  set(tests "with tests")
else()
  set(tests "without tests")
endif()

message(STATUS "
   Specter's library ${PROJECT_VERSION}, ${CMAKE_BUILD_TYPE}, ${tests}
     Compiler   ${compiler}  (${CMAKE_CXX_COMPILER})
     Qt         ${Qt6_VERSION}  (${Qt6_DIR})
     gRPC       ${grpc}
     It fits    ${fits}
")

set(json "{}")
foreach(name IN ITEMS compiler fits grpc)
  string(REPLACE "\\" "/" value "${${name}}")
  string(JSON json SET "${json}" "${name}" "\"${value}\"")
endforeach()
string(JSON json SET "${json}" "qt" "\"${Qt6_VERSION}\"")
string(JSON json SET "${json}" "configuration" "\"${CMAKE_BUILD_TYPE}\"")
file(WRITE "${CMAKE_BINARY_DIR}/specter-build.json" "${json}\n")
