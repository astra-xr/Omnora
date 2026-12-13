cmake_minimum_required(VERSION 3.21)
project(OmnoraVisualLabTests LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
find_package(Qt6 6.5 REQUIRED COMPONENTS Quick QuickTest)
qt_standard_project_setup(REQUIRES 6.5)
set(optics "${CMAKE_CURRENT_SOURCE_DIR}/../../desktop/qml/visual")
qt_add_executable(OmnoraVisualLabTests runner.cpp "${optics}/LabOptics.cpp" "${optics}/LabOptics.h")
target_include_directories(OmnoraVisualLabTests PRIVATE "${optics}")
target_link_libraries(OmnoraVisualLabTests PRIVATE Qt6::Quick Qt6::QuickTest)

# Exercise the real source through a standalone Qt Quick Test executable.
# The app normally gets its singleton declaration from qt_add_qml_module;
# provide the same declaration in the isolated test tree, not in production.
set(fixture "${CMAKE_CURRENT_BINARY_DIR}/production-fixture")
get_filename_component(project_root "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
file(GLOB_RECURSE fixture_ui CONFIGURE_DEPENDS RELATIVE "${project_root}"
    "${project_root}/desktop/qml/*.qml" "${project_root}/desktop/qml/*.js")
file(GLOB fixture_tests CONFIGURE_DEPENDS RELATIVE "${project_root}"
    "${CMAKE_CURRENT_SOURCE_DIR}/*.qml" "${CMAKE_CURRENT_SOURCE_DIR}/*.js")
foreach(src IN LISTS fixture_ui fixture_tests)
    configure_file("${project_root}/${src}" "${fixture}/${src}" COPYONLY)
endforeach()
file(WRITE "${fixture}/desktop/qml/qmldir" "singleton Theme 1.0 Theme.qml\n")
target_compile_definitions(OmnoraVisualLabTests PRIVATE QUICK_TEST_SOURCE_DIR="${fixture}/tests/visual")
