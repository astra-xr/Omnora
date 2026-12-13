set(DESKTOP "${PROJECT_SOURCE_DIR}/desktop")

function(add_omnora_desktop_test name source)
    add_executable(${name} "${source}" ${ARGN})
    target_include_directories(${name} PRIVATE "${DESKTOP}")
    target_link_libraries(${name} PRIVATE Qt6::Core Qt6::Sql)
    if(MSVC)
        target_compile_options(${name} PRIVATE /utf-8)
    endif()
    add_test(NAME ${name} COMMAND ${name})
endfunction()

add_omnora_desktop_test(verify_job_preflight verify_job_preflight.cpp "${DESKTOP}/jobpreflight.cpp")
add_omnora_desktop_test(verify_rule_activity verify_rule_activity.cpp
    "${DESKTOP}/flowschedule.cpp" "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_history_review test_history_review.cpp)
add_omnora_desktop_test(verify_workflow_samples verify_workflow_samples.cpp "${DESKTOP}/workflowsamples.cpp")
add_omnora_desktop_test(verify_task_history_reports verify_task_history_reports.cpp
    "${DESKTOP}/taskhistoryreview.cpp" "${DESKTOP}/reportexports.cpp")
add_omnora_desktop_test(verify_queue_policy verify_queue_policy.cpp "${DESKTOP}/queuepolicy.cpp")
add_omnora_desktop_test(verify_task_reply verify_task_reply.cpp "${DESKTOP}/taskreplydecoder.cpp")
add_omnora_desktop_test(verify_task_completion verify_task_completion.cpp
    "${DESKTOP}/taskcompletion.cpp" "${DESKTOP}/taskresultoutputs.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_task_worker_lifecycle verify_task_worker_lifecycle.cpp "${DESKTOP}/taskworkerlifecycle.cpp")
add_subdirectory(library-comparison)

add_omnora_desktop_test(verify_desktop_wallpaper verify_desktop_wallpaper.cpp "${DESKTOP}/desktopwallpaper.cpp")
target_link_libraries(verify_desktop_wallpaper PRIVATE Qt6::Gui)
if(WIN32)
    target_link_libraries(verify_desktop_wallpaper PRIVATE user32)
endif()
