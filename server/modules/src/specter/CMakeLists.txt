# The library that is put into the application under test.
set(include_dir "${SPECTER_SERVER_DIR}/modules/include/specter")

set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

# ------------------------------------------------ Input at the window ------------------------------------------------- #

# Replayed input enters Qt where QtTest's does (input/window.cpp). QtGui exports
# these functions for QtTest, without a promise to keep them: a Qt without them
# still gets a server, whose input is sent to the widgets directly.
include(CMakePushCheckState)
include(CheckCXXSourceCompiles)
cmake_push_check_state(RESET)
set(CMAKE_REQUIRED_LIBRARIES Qt6::Gui)
set(CMAKE_REQUIRED_QUIET ON)
check_cxx_source_compiles("
#include <QtGui/QWindow>
#include <QtGui/QInputEvent>
QT_BEGIN_NAMESPACE
Q_GUI_EXPORT void qt_handleMouseEvent(
    QWindow *window, const QPointF &local, const QPointF &global, Qt::MouseButtons state,
    Qt::MouseButton button, QEvent::Type type, Qt::KeyboardModifiers mods, int timestamp);
Q_GUI_EXPORT void qt_handleKeyEvent(
    QWindow *window, QEvent::Type t, int k, Qt::KeyboardModifiers mods, const QString &text,
    bool autorep, ushort count);
QT_END_NAMESPACE
int main()
{
    qt_handleMouseEvent(nullptr, {}, {}, {}, Qt::NoButton, QEvent::MouseMove, {}, 0);
    qt_handleKeyEvent(nullptr, QEvent::KeyPress, 0, {}, {}, false, 1);
}" SPECTER_WINDOW_INPUT)
cmake_pop_check_state()
if(SPECTER_WINDOW_INPUT)
  message(STATUS "Replayed input goes in at the window, as QtTest's does")
else()
  message(
    WARNING
      "This Qt does not export qt_handleMouseEvent and qt_handleKeyEvent as expected: replayed input will be sent to "
      "the widgets directly, without focus changes, hover, shortcuts and closing popups. If Qt has them and the check "
      "failed for another reason (see CMakeFiles/CMakeConfigureLog.yaml), configure with -DSPECTER_WINDOW_INPUT=ON.")
endif()

# -------------------------------------------------- The protocol ------------------------------------------------------ #

# Objects of their own, so that the generated code is compiled without our warnings and analysers.
add_library(specter_proto OBJECT)
specter_target_defaults(specter_proto)
specter_generate_protocol(specter_proto "${SPECTER_SERVER_DIR}/proto/specter/specter.proto"
                          "${CMAKE_CURRENT_BINARY_DIR}/generated/specter_proto")
target_include_directories(specter_proto PUBLIC "${CMAKE_CURRENT_BINARY_DIR}/generated")
target_link_libraries(specter_proto PUBLIC gRPC::grpc++ protobuf::libprotobuf)
set_target_properties(specter_proto PROPERTIES AUTOMOC OFF AUTORCC OFF)

# --------------------------------------------------- The library ------------------------------------------------------ #

add_library(
  specter SHARED
  build.cpp
  inject.cpp
  module.cpp
  log/log.cpp
  log/rpc.cpp
  server/server.cpp
  server/call.cpp
  server/gui.cpp
  server/loop.cpp
  service/application.cpp
  service/marker.cpp
  service/recorder.cpp
  service/object.cpp
  service/keyboard.cpp
  service/mouse.cpp
  service/previewer.cpp
  service/utils.cpp
  service/value.cpp
  search/utils.cpp
  search/items.cpp
  search/query.cpp
  search/id.cpp
  search/register.cpp
  search/searcher.cpp
  search/strategy.cpp
  observe/tree/action.cpp
  observe/tree/observer.cpp
  observe/property/action.cpp
  observe/property/observer.cpp
  observe/preview/observer.cpp
  mark/marker.cpp
  mark/widget_marker.cpp
  mark/widget_tooltip.cpp
  input/injected.cpp
  input/keyboard.cpp
  input/mouse.cpp
  input/utils.cpp
  input/window.cpp
  record/bus.cpp
  record/resolver.cpp
  record/consumer.cpp
  record/replayer.cpp
  record/replay.cpp
  record/replay_tools.cpp
  record/replays/action.cpp
  record/replays/button.cpp
  record/replays/calendar.cpp
  record/replays/containers.cpp
  record/replays/drag.cpp
  record/replays/graphicsview.cpp
  record/replays/itemview.cpp
  record/replays/text.cpp
  record/replays/value.cpp
  record/replays/widget.cpp
  record/item_path.cpp
  record/graphics_item.cpp
  record/raw.cpp
  record/hidden_fields.cpp
  record/recorder.cpp
  record/translator.cpp
  record/translators/button.cpp
  record/translators/calendar.cpp
  record/translators/range.cpp
  record/translators/text.cpp
  record/translators/containers.cpp
  record/translators/menu.cpp
  record/translators/itemview.cpp
  record/translators/graphicsview.cpp
  ${SPECTER_GENERATED_INCLUDE_DIR}/specter/config.h
  ${include_dir}/export.h
  ${include_dir}/module.h
  ${include_dir}/log/log.h
  ${include_dir}/log/rpc.h
  ${include_dir}/server/service.h
  ${include_dir}/server/server.h
  ${include_dir}/server/call.h
  ${include_dir}/server/gui.h
  ${include_dir}/server/loop.h
  ${include_dir}/service/application.h
  ${include_dir}/service/marker.h
  ${include_dir}/service/recorder.h
  ${include_dir}/service/recorder_wire.h
  ${include_dir}/service/object.h
  ${include_dir}/service/keyboard.h
  ${include_dir}/service/mouse.h
  ${include_dir}/service/previewer.h
  ${include_dir}/service/utils.h
  ${include_dir}/service/value.h
  ${include_dir}/search/utils.h
  ${include_dir}/search/items.h
  ${include_dir}/search/query.h
  ${include_dir}/search/id.h
  ${include_dir}/search/register.h
  ${include_dir}/search/searcher.h
  ${include_dir}/search/strategy.h
  ${include_dir}/observe/tree/action.h
  ${include_dir}/observe/tree/observer.h
  ${include_dir}/observe/property/action.h
  ${include_dir}/observe/property/observer.h
  ${include_dir}/observe/preview/observer.h
  ${include_dir}/mark/marker.h
  ${include_dir}/mark/widget_marker.h
  ${include_dir}/mark/widget_tooltip.h
  ${include_dir}/input/injected.h
  ${include_dir}/input/keyboard.h
  ${include_dir}/input/mouse.h
  ${include_dir}/input/utils.h
  ${include_dir}/input/window.h
  ${include_dir}/record/event.h
  ${include_dir}/record/bus.h
  ${include_dir}/record/resolver.h
  ${include_dir}/record/consumer.h
  ${include_dir}/record/replayer.h
  ${include_dir}/record/replay.h
  ${include_dir}/record/replay_tools.h
  ${include_dir}/record/item_path.h
  ${include_dir}/record/graphics_item.h
  ${include_dir}/record/loop.h
  ${include_dir}/record/raw.h
  ${include_dir}/record/hidden_fields.h
  ${include_dir}/record/recorder.h
  ${include_dir}/record/translator.h
  "${SPECTER_SERVER_DIR}/modules/resource/specter/specter.qrc")
add_library(specter::specter ALIAS specter)

specter_target_defaults(specter)
specter_target_warnings(specter)
specter_target_analyzers(specter)
set_target_properties(specter PROPERTIES DEFINE_SYMBOL SPECTER_EXPORTS DEBUG_POSTFIX -d)

target_include_directories(
  specter
  PUBLIC "${SPECTER_GENERATED_INCLUDE_DIR}" "${SPECTER_SERVER_DIR}/modules/include"
  PRIVATE "${SPECTER_SERVER_DIR}/modules/src")
target_link_libraries(
  specter
  PUBLIC Qt6::Core Qt6::Widgets Qt6::Network
  PRIVATE specter_proto)
if(SPECTER_WINDOW_INPUT)
  target_compile_definitions(specter PRIVATE SPECTER_WINDOW_INPUT)
endif()

if(UNIX)
  # The application may have a gRPC, Protobuf or OpenSSL of its own: what is linked into this library stays in it.
  target_link_options(specter PRIVATE LINKER:--exclude-libs,ALL)
  if(NOT SPECTER_SANITIZE)
    target_link_options(specter PRIVATE LINKER:--no-undefined)
  endif()
endif()
