# The server's own tests: one program per file, <module>/<name>_tests.cpp -> specter_<module>_<name>_tests.
set(CMAKE_AUTOMOC ON)

# Port 0: the library is in the tests, but nobody wants its server there.
set(test_env "SPECTER_SERVER_PORT=0")
if(SPECTER_SANITIZE)
  # What Qt and the system's libraries keep until the end of the process would fail every program.
  list(APPEND test_env "ASAN_OPTIONS=detect_leaks=0")
endif()
set(test_path)
if(WIN32)
  set(test_path "PATH=path_list_prepend:$<TARGET_FILE_DIR:Qt6::Core>" "PATH=path_list_prepend:$<TARGET_FILE_DIR:specter>")
  if(DEPS_DIR)
    list(APPEND test_path "PATH=path_list_prepend:${DEPS_DIR}/bin")
  endif()
endif()

function(_specter_test name)
  specter_target_defaults(${name})
  specter_target_warnings(${name})
  target_include_directories(${name} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
  add_test(NAME ${name} COMMAND ${name})
  set_tests_properties(${name} PROPERTIES LABELS server TIMEOUT 300 ENVIRONMENT "QT_QPA_PLATFORM=offscreen;${test_env}"
                                          ENVIRONMENT_MODIFICATION "${test_path}")
endfunction()

function(specter_add_test name)
  add_executable(${name} ${ARGN})
  target_link_libraries(${name} PRIVATE specter::specter Qt6::Widgets Qt6::Test)
  _specter_test(${name})
endfunction()

# Tests that speak the protocol. The generated classes are private to the library, and a second copy of them cannot live in
# one process, so these tests are built from the library's own objects instead of being linked to it.
function(specter_add_server_test name)
  add_executable(${name} ${ARGN} $<TARGET_OBJECTS:specter> $<TARGET_OBJECTS:specter_proto>)
  target_link_libraries(${name} PRIVATE Qt6::Widgets Qt6::Network Qt6::Test gRPC::grpc++ protobuf::libprotobuf)
  if(NOT DEPS_DIR AND TARGET absl::synchronization)
    # The generated code calls Abseil itself. With shared libraries a program has to name that one too.
    target_link_libraries(${name} PRIVATE absl::synchronization)
  endif()
  target_include_directories(
    ${name}
    PRIVATE $<TARGET_PROPERTY:specter,INTERFACE_INCLUDE_DIRECTORIES>
            $<TARGET_PROPERTY:specter_proto,INTERFACE_INCLUDE_DIRECTORIES>)
  # The objects were compiled as parts of the library; what the test sees of them has to say the same.
  target_compile_definitions(${name} PRIVATE SPECTER_EXPORTS)
  _specter_test(${name})
endfunction()

specter_add_test(specter_log_tests log/log_tests.cpp)
specter_add_test(specter_search_tests search/search_tests.cpp)
specter_add_test(specter_search_items_tests search/items_tests.cpp)
specter_add_test(specter_input_tests input/input_tests.cpp)
specter_add_test(specter_observe_tree_tests observe/tree_tests.cpp)
specter_add_test(specter_observe_property_tests observe/property_tests.cpp)

# The server with a client beside it: threads, shutdown, the calls of the protocol
specter_add_server_test(specter_server_server_tests server/server_tests.cpp)
specter_add_server_test(specter_server_calls_tests server/calls_tests.cpp)
specter_add_server_test(specter_server_value_tests server/value_tests.cpp)

# How the library gets into an application and out of it: a program that loads it,
# and a test that starts this program and talks to it. Nothing of specter is linked.
add_executable(specter_start_app server/start_app.cpp)
target_link_libraries(specter_start_app PRIVATE Qt6::Widgets Qt6::Network)
specter_target_defaults(specter_start_app)
specter_target_warnings(specter_start_app)
add_dependencies(specter_start_app specter)
specter_add_server_test(specter_server_start_tests server/start_tests.cpp)
add_dependencies(specter_server_start_tests specter_start_app)
if(SPECTER_SANITIZE)
  # The sanitizer's library has to be the first one in a process, so ours cannot be loaded before it.
  target_compile_definitions(specter_server_start_tests PRIVATE SPECTER_NO_PRELOAD)
endif()
set_property(
  TEST specter_server_start_tests
  APPEND
  PROPERTY ENVIRONMENT "SPECTER_TEST_APP=$<TARGET_FILE:specter_start_app>"
           "SPECTER_TEST_LIBRARY=$<TARGET_FILE:specter>")

# record/: bus, consumer, wire, resolver, replayer, raw input and the event-driven
# recorder with its translators
specter_add_test(specter_record_bus_tests record/bus_tests.cpp)
specter_add_test(specter_record_consumer_tests record/consumer_tests.cpp)
specter_add_test(specter_record_wire_tests record/wire_tests.cpp)
specter_add_test(specter_record_resolver_tests record/resolver_tests.cpp)
specter_add_test(specter_record_replayer_tests record/replayer_tests.cpp)
specter_add_test(specter_record_raw_tests record/raw_tests.cpp)
specter_add_test(specter_record_raw_keys_tests record/raw_keys_tests.cpp)
specter_add_test(specter_record_translator_tests record/translator_tests.cpp)
specter_add_test(specter_record_roundtrip_tests record/roundtrip_tests.cpp)

# Drag and drop needs a real window system: Qt's offscreen platform has none. Where
# there is no X server to start, the tests are skipped; elsewhere they can be run by
# hand with the platform of the desktop. They move the mouse.
specter_add_test(specter_record_drag_tests record/drag_tests.cpp)
find_program(SPECTER_XVFB_RUN xvfb-run)
mark_as_advanced(SPECTER_XVFB_RUN)
if(SPECTER_XVFB_RUN AND UNIX AND NOT APPLE)
  add_test(NAME specter_record_drag_xcb_tests
           COMMAND ${SPECTER_XVFB_RUN} -a $<TARGET_FILE:specter_record_drag_tests>)
  set_tests_properties(
    specter_record_drag_xcb_tests
    PROPERTIES LABELS server ENVIRONMENT "QT_QPA_PLATFORM=xcb;${test_env}")
endif()
