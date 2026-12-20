find_package(Doxygen REQUIRED)

configure_file(Doxyfile.in "${CMAKE_CURRENT_BINARY_DIR}/docs/Doxyfile" @ONLY)
add_custom_target(
  docs_doxygen ALL
  COMMAND Doxygen::doxygen "${CMAKE_CURRENT_BINARY_DIR}/docs/Doxyfile"
  WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
  COMMENT "Generating the documentation of the sources with Doxygen"
  VERBATIM)
