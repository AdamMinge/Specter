# Qt 6, Protobuf and gRPC.
#
# The library goes into applications that are there already, so it has to be built with their Qt, and on Windows with their
# compiler and runtime. That is why nothing is downloaded here:
#   DEPS_DIR set      the prebuilt libraries the applications are built with: include/, lib/, bin/, and Qt in it or in
#                     a folder in it. No CMake packages are needed for Protobuf and gRPC in there.
#   DEPS_DIR empty    what CMake finds on the system (CMAKE_PREFIX_PATH adds folders).
#   Qt6_ROOT          the folder of Qt, where it is in neither of them.
#
# Afterwards there are Qt6::*, protobuf::libprotobuf, gRPC::grpc++ and the function specter_generate_protocol.
include_guard(GLOBAL)

set(DEPS_DIR "" CACHE PATH "The folder with the prebuilt Qt 6, Protobuf and gRPC; empty: what the system has")
set(Qt6_ROOT "" CACHE PATH "The folder of Qt 6, when it is not in DEPS_DIR and not the one of the system")
if(Qt6_ROOT)
  file(GLOB qt "${Qt6_ROOT}/lib*/cmake/Qt6/Qt6Config.cmake")
  if(NOT qt)
    message(FATAL_ERROR "Qt6_ROOT is '${Qt6_ROOT}', and there is no Qt 6 in it (lib/cmake/Qt6).")
  endif()
endif()

# ------------------------------------------------------- DEPS_DIR ------------------------------------------------------- #

# The names as a Debug build needs them. Protobuf, zlib and others put a "d" behind the names of their debug libraries, and
# Visual C++ links only those with a Debug library. Where there is none, the plain name may be a debug library, too.
function(_specter_names out)
  set(names ${ARGN})
  if(WIN32 AND CMAKE_BUILD_TYPE STREQUAL "Debug")
    list(TRANSFORM names APPEND "d")
    list(APPEND names ${ARGN})
  endif()
  set(${out} "${names}" PARENT_SCOPE)
endfunction()

# The first of the names that is there; without one the build cannot go on.
function(_specter_library out)
  _specter_names(names ${ARGN})
  find_library(SPECTER_LIB_${out} NAMES ${names} PATHS "${DEPS_DIR}/lib" "${DEPS_DIR}/lib64" NO_DEFAULT_PATH)
  mark_as_advanced(SPECTER_LIB_${out})
  if(NOT SPECTER_LIB_${out})
    list(JOIN ARGN " or " names)
    message(FATAL_ERROR "The library ${names} is not in ${DEPS_DIR}/lib. Is DEPS_DIR the folder with Qt, Protobuf and gRPC? "
      "Libraries with other names can be given in SPECTER_PROTOBUF_LIBRARIES and SPECTER_GRPC_LIBRARIES.")
  endif()
  set(${out} "${SPECTER_LIB_${out}}" PARENT_SCOPE)
endfunction()

# Those of the names that are there: which ones belong to gRPC depends on its version and on how it was built.
function(_specter_libraries_there out)
  set(found)
  foreach(name IN LISTS ARGN)
    _specter_names(names ${name})
    find_library(SPECTER_LIB_${name} NAMES ${names} PATHS "${DEPS_DIR}/lib" "${DEPS_DIR}/lib64" NO_DEFAULT_PATH)
    mark_as_advanced(SPECTER_LIB_${name})
    if(SPECTER_LIB_${name})
      list(APPEND found "${SPECTER_LIB_${name}}")
    endif()
  endforeach()
  set(${out} "${found}" PARENT_SCOPE)
endfunction()

function(_specter_use_deps_dir)
  if(NOT IS_DIRECTORY "${DEPS_DIR}")
    message(FATAL_ERROR "DEPS_DIR is '${DEPS_DIR}', and there is no such folder. "
      "Set it in CMakeUserPresets.json, with -DDEPS_DIR=<folder>, or in the environment as SPECTER_DEPS_DIR.")
  endif()

  if(NOT SPECTER_PROTOBUF_LIBRARIES)
    _specter_library(protobuf libprotobuf protobuf)
    file(GLOB abseil "${DEPS_DIR}/lib/absl_*.lib" "${DEPS_DIR}/lib/libabsl_*.a")
    set(abseil_is_a_dll OFF)
    if(NOT abseil)
      _specter_libraries_there(abseil abseil_dll)
      if(WIN32 AND abseil)
        set(abseil_is_a_dll ON)
      endif()
    endif()
    _specter_libraries_there(more utf8_range utf8_validity)
    set(SPECTER_PROTOBUF_LIBRARIES "${protobuf}" ${abseil} ${more})
  endif()
  if(NOT SPECTER_GRPC_LIBRARIES)
    _specter_library(grpcpp grpc++)
    _specter_library(grpc grpc)
    _specter_library(gpr gpr)
    _specter_libraries_there(more
      address_sorting cares re2
      libupb upb upb_base_lib upb_json_lib upb_mem_lib upb_message_lib upb_mini_descriptor_lib upb_mini_table_lib upb_hash_lib
      upb_lex_lib upb_textformat_lib upb_wire_lib upb_reflection_lib utf8_range_lib
      ssl crypto libssl libcrypto z zlibstatic)
    set(SPECTER_GRPC_LIBRARIES "${grpcpp}" "${grpc}" "${gpr}" ${more})
  endif()

  # Static libraries need each other in both directions. Visual C++ does not mind, other linkers have to be told.
  set(libraries ${SPECTER_GRPC_LIBRARIES} ${SPECTER_PROTOBUF_LIBRARIES})
  list(REMOVE_DUPLICATES libraries)
  if(WIN32)
    list(APPEND libraries ws2_32 crypt32 iphlpapi bcrypt dbghelp)
    set(system)
  else()
    find_package(Threads REQUIRED)
    set(system Threads::Threads ${CMAKE_DL_LIBS})
  endif()
  if(CMAKE_LINK_GROUP_USING_RESCAN_SUPPORTED OR CMAKE_CXX_LINK_GROUP_USING_RESCAN_SUPPORTED)
    list(JOIN libraries "," libraries)
    set(libraries "$<LINK_GROUP:RESCAN,${libraries}>")
  endif()

  add_library(protobuf::libprotobuf INTERFACE IMPORTED GLOBAL)
  add_library(gRPC::grpc++ INTERFACE IMPORTED GLOBAL)
  foreach(target IN ITEMS protobuf::libprotobuf gRPC::grpc++)
    set_target_properties(${target} PROPERTIES
      INTERFACE_INCLUDE_DIRECTORIES "${DEPS_DIR}/include"
      INTERFACE_LINK_LIBRARIES "${libraries};${system}")
    if(abseil_is_a_dll)  # its headers have to be told that it is one
      set_property(TARGET ${target} PROPERTY INTERFACE_COMPILE_DEFINITIONS ABSL_CONSUME_DLL)
    endif()
  endforeach()

  find_program(SPECTER_PROTOC_EXECUTABLE protoc PATHS "${DEPS_DIR}/bin" NO_DEFAULT_PATH)
  find_program(SPECTER_GRPC_CPP_PLUGIN grpc_cpp_plugin PATHS "${DEPS_DIR}/bin" NO_DEFAULT_PATH)
  if(NOT SPECTER_PROTOC_EXECUTABLE OR NOT SPECTER_GRPC_CPP_PLUGIN)
    message(FATAL_ERROR "protoc or grpc_cpp_plugin is not in ${DEPS_DIR}/bin. "
      "Programs elsewhere can be given in SPECTER_PROTOC_EXECUTABLE and SPECTER_GRPC_CPP_PLUGIN; they have to fit the libraries.")
  endif()
endfunction()

# ------------------------------------------------------ the system ------------------------------------------------------ #

function(_specter_use_system)
  find_package(Protobuf QUIET GLOBAL)
  find_package(gRPC CONFIG QUIET GLOBAL)
  if(NOT TARGET protobuf::libprotobuf OR NOT TARGET gRPC::grpc++)
    message(FATAL_ERROR "Protobuf and gRPC were not found. Either set DEPS_DIR to the folder with the prebuilt Qt 6, Protobuf and "
      "gRPC of your applications (`./dev setup --deps <folder>`), or install them, or build in the container "
      "(`./dev build --container`).")
  endif()
  set(SPECTER_PROTOC_EXECUTABLE "$<TARGET_FILE:protobuf::protoc>" PARENT_SCOPE)
  set(SPECTER_GRPC_CPP_PLUGIN "$<TARGET_FILE:gRPC::grpc_cpp_plugin>" PARENT_SCOPE)
endfunction()

# -------------------------------------------------------- both ---------------------------------------------------------- #

if(DEPS_DIR)
  _specter_use_deps_dir()
  list(PREPEND CMAKE_PREFIX_PATH "${DEPS_DIR}")
  # Or Qt is in a folder of its own in there: Qt_common/, or 6.8.2/msvc2022_64/ as its installer has it.
  file(GLOB inside "${DEPS_DIR}/*/lib*/cmake/Qt6/Qt6Config.cmake" "${DEPS_DIR}/*/*/lib*/cmake/Qt6/Qt6Config.cmake")
  foreach(config IN LISTS inside)
    cmake_path(SET folder NORMALIZE "${config}/../../../..")
    list(PREPEND CMAKE_PREFIX_PATH "${folder}")
  endforeach()
else()
  _specter_use_system()
endif()

find_package(Qt6 6.2 REQUIRED COMPONENTS Core Gui Widgets Network)
if(SPECTER_BUILD_TESTS)
  find_package(Qt6 6.2 REQUIRED COMPONENTS Test)
endif()
if(MSVC AND CMAKE_BUILD_TYPE STREQUAL "Debug")
  get_target_property(debug_qt Qt6::Core IMPORTED_IMPLIB_DEBUG)
  if(NOT debug_qt)
    message(WARNING "This Qt has no Debug build, so the applications built with it are Release ones. Visual C++ keeps the two "
      "apart: a Debug library neither links with it nor fits them. Build with the preset for Release.")
  endif()
endif()

# Adds the C++ code of the protocol to the target: <folder>/<name>.pb.h and .grpc.pb.h, and their sources.
function(specter_generate_protocol target proto folder)
  cmake_path(GET proto PARENT_PATH proto_folder)
  cmake_path(GET proto STEM name)
  file(MAKE_DIRECTORY "${folder}")
  set(google)  # a protoc that is not in DEPS_DIR/bin does not find Google's own protocols
  if(DEPS_DIR AND EXISTS "${DEPS_DIR}/include/google/protobuf/empty.proto")
    set(google "--proto_path=${DEPS_DIR}/include")
  endif()
  set(made "${folder}/${name}.pb.h" "${folder}/${name}.pb.cc" "${folder}/${name}.grpc.pb.h" "${folder}/${name}.grpc.pb.cc")
  add_custom_command(
    OUTPUT ${made}
    COMMAND "${SPECTER_PROTOC_EXECUTABLE}" "--proto_path=${proto_folder}" ${google} "--cpp_out=${folder}" "--grpc_out=${folder}"
            "--plugin=protoc-gen-grpc=${SPECTER_GRPC_CPP_PLUGIN}" "${proto}"
    DEPENDS "${proto}"
    COMMENT "Generating the C++ code of ${name}.proto"
    VERBATIM)
  target_sources(${target} PRIVATE ${made})
endfunction()
