# config.h has the version in it.
set(SPECTER_GENERATED_INCLUDE_DIR "${CMAKE_CURRENT_BINARY_DIR}/include")
configure_file(include/specter/config.h.in "${SPECTER_GENERATED_INCLUDE_DIR}/specter/config.h")

add_subdirectory(src/specter)
