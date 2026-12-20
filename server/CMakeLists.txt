# The C++ side of Specter: the library that goes into the application under test.
set(SPECTER_SERVER_DIR "${CMAKE_CURRENT_SOURCE_DIR}")

add_subdirectory(modules)
if(SPECTER_BUILD_DOCUMENTATION)
  add_subdirectory(docs)
endif()
if(SPECTER_BUILD_TESTS)
  add_subdirectory(tests)
endif()
