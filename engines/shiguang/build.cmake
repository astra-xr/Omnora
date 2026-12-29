# Offline build: WebP dependencies are vendored.
find_program(OMNORA_GO_EXECUTABLE NAMES go REQUIRED)
set(media_dir "${CMAKE_CURRENT_LIST_DIR}")
set(media_bin "${CMAKE_CURRENT_BINARY_DIR}/OmnoraNetworkMedia${CMAKE_EXECUTABLE_SUFFIX}")
file(GLOB_RECURSE media_sources CONFIGURE_DEPENDS "${media_dir}/*.go" "${media_dir}/ui/*" "${media_dir}/*.syso")
set(media_flags "-s -w")
if(WIN32)
    string(APPEND media_flags " -H=windowsgui")
endif()
set(media_go "${CMAKE_COMMAND}" -E env GOPROXY=off GOTOOLCHAIN=local CGO_ENABLED=0 "${OMNORA_GO_EXECUTABLE}")
add_custom_command(OUTPUT "${media_bin}"
    COMMAND ${media_go} build -mod=vendor -buildvcs=false -trimpath "-ldflags=${media_flags}" -o "${media_bin}" .
    DEPENDS ${media_sources} "${media_dir}/go.mod" "${media_dir}/go.sum" "${media_dir}/vendor/modules.txt" "${media_dir}/douyin/search_dom.js"
    WORKING_DIRECTORY "${media_dir}" VERBATIM)
add_custom_target(OmnoraMediaWorker ALL DEPENDS "${media_bin}")
add_dependencies(Omnora OmnoraMediaWorker)
if(CMAKE_CONFIGURATION_TYPES)
    add_custom_command(TARGET OmnoraMediaWorker POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${media_bin}" "$<TARGET_FILE_DIR:Omnora>/OmnoraNetworkMedia${CMAKE_EXECUTABLE_SUFFIX}" VERBATIM)
endif()
install(PROGRAMS "${media_bin}" DESTINATION .)
install(FILES "${media_dir}/vendor/github.com/Eyevinn/mp4ff/LICENSE" DESTINATION licenses/network-media/mp4ff)
install(FILES "${media_dir}/Shiguang.txt" "${media_dir}/GO-LICENSE.txt" DESTINATION licenses/network-media)
install(FILES "${media_dir}/vendor/golang.org/x/image/LICENSE"
              "${media_dir}/vendor/golang.org/x/image/PATENTS"
        DESTINATION licenses/network-media/x-image)
if(OMNORA_BUILD_TESTS)
    add_test(NAME network_media_engine COMMAND ${media_go} test -mod=vendor -buildvcs=false ./...
             WORKING_DIRECTORY "${media_dir}")
endif()
