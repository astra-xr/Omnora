# All UI files and dependencies are embedded by Go. Installed modules are
# resolved relative to Omnora.exe, never via PATH or the development tree.
set(work_dir "${CMAKE_CURRENT_LIST_DIR}")
target_sources(Omnora PRIVATE desktop/workspaces.cpp desktop/workspaces.h)
file(GLOB_RECURSE work_common CONFIGURE_DEPENDS
    "${work_dir}/host/*" "${work_dir}/vendor/*" "${work_dir}/go.*")
foreach(name Feidu Lueying Zhaixing)
    qt_add_resources(Omnora "${name}_icon" PREFIX "/modules/${name}" BASE "${work_dir}/${name}"
        FILES "${work_dir}/${name}/icon.png" "${work_dir}/${name}/ui/icon.svg")
    if(WIN32)
        file(GLOB_RECURSE work_sources CONFIGURE_DEPENDS
            "${work_dir}/${name}/*.go" "${work_dir}/${name}/*.syso" "${work_dir}/${name}/ui/*")
        set(bin "${CMAKE_CURRENT_BINARY_DIR}/modules/${name}.exe")
        add_custom_command(OUTPUT "${bin}"
            COMMAND "${CMAKE_COMMAND}" -E make_directory "${CMAKE_CURRENT_BINARY_DIR}/modules"
            COMMAND ${media_go} build -mod=vendor -buildvcs=false -trimpath "-ldflags=-s -w -H=windowsgui"
                    -o "${bin}" "./${name}"
            DEPENDS ${work_sources} ${work_common} "${work_dir}/build.cmake"
            WORKING_DIRECTORY "${work_dir}" VERBATIM)
        add_custom_target(Omnora${name} ALL DEPENDS "${bin}"
            COMMAND "${CMAKE_COMMAND}" -E make_directory "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>/modules"
            COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${bin}" "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>/modules/")
        add_dependencies(Omnora Omnora${name})
        install(PROGRAMS "${bin}" DESTINATION modules)
        install(FILES "${work_dir}/${name}/ui/NOTICES.txt" DESTINATION "licenses/modules/${name}")
    endif()
endforeach()
if(WIN32)
    install(FILES "${work_dir}/Lueying/ui/gif-license.txt" DESTINATION licenses/modules/Lueying)
    install(DIRECTORY "${work_dir}/vendor/" DESTINATION licenses/modules/dependencies
            FILES_MATCHING PATTERN "LICENSE*" PATTERN "PATENTS*" PATTERN "COPYING*")
endif()
if(OMNORA_BUILD_TESTS AND (WIN32 OR CMAKE_SYSTEM_NAME STREQUAL "Linux"))
    add_test(NAME workspace_engines COMMAND ${media_go} test -mod=vendor -buildvcs=false ./...
             WORKING_DIRECTORY "${work_dir}")
endif()
