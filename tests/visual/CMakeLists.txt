cmake_minimum_required(VERSION 3.21)
project(OmnoraVisualLabTests LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
find_package(Qt6 6.5 REQUIRED COMPONENTS Quick QuickTest)
qt_standard_project_setup(REQUIRES 6.5)
set(optics "${CMAKE_CURRENT_SOURCE_DIR}/../../desktop/qml/visual")
qt_add_executable(OmnoraVisualLabTests runner.cpp "${optics}/LabOptics.cpp" "${optics}/LabOptics.h")
qt_add_resources(OmnoraVisualLabTests shiguang_icon PREFIX "/modules/Shiguang"
    BASE "${CMAKE_CURRENT_SOURCE_DIR}/../../engines/shiguang/ui"
    FILES "${CMAKE_CURRENT_SOURCE_DIR}/../../engines/shiguang/ui/logo.svg")
foreach(name Feidu Lueying Zhaixing)
    set(work_dir "${CMAKE_CURRENT_SOURCE_DIR}/../../engines/workspaces/${name}")
    qt_add_resources(OmnoraVisualLabTests "${name}_icon" PREFIX "/modules/${name}" BASE "${work_dir}"
        FILES "${work_dir}/icon.png")
endforeach()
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

enable_testing()
add_test(NAME visual_chrome COMMAND OmnoraVisualLabTests)
set(session_args "-Dapp=$<TARGET_FILE:OmnoraVisualLabTests>" "-Dfixture=${fixture}")
set(session_script "${CMAKE_CURRENT_SOURCE_DIR}/wallpaper_session.cmake")
add_test(NAME visual_wallpaper_restarts COMMAND "${CMAKE_COMMAND}" ${session_args} -P "${session_script}")
# The simulated screens require Qt's configurable offscreen platform plugin.
if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND Qt6_VERSION VERSION_GREATER_EQUAL 6.8)
    add_test(NAME visual_mixed_dpi COMMAND "${CMAKE_COMMAND}" ${session_args} -Dmixed_dpi=ON -P "${session_script}")
endif()
