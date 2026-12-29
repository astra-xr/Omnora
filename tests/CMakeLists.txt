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

if(WIN32)
    add_omnora_desktop_test(verify_workspaces verify_workspaces.cpp "${DESKTOP}/workspaces.cpp" "${DESKTOP}/workspaces.h")
endif()

add_omnora_desktop_test(verify_job_preflight verify_job_preflight.cpp "${DESKTOP}/jobpreflight.cpp")
add_omnora_desktop_test(verify_rule_activity verify_rule_activity.cpp
    "${DESKTOP}/flowschedule.cpp" "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_history_review test_history_review.cpp)
add_omnora_desktop_test(verify_flow_review_receipt verify_flow_review_receipt.cpp)
add_omnora_desktop_test(verify_workflow_samples verify_workflow_samples.cpp "${DESKTOP}/workflowsamples.cpp")
add_omnora_desktop_test(verify_task_history_reports verify_task_history_reports.cpp
    "${DESKTOP}/taskhistoryreview.cpp" "${DESKTOP}/reportexports.cpp"
    "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_queue_policy verify_queue_policy.cpp "${DESKTOP}/queuepolicy.cpp")
add_omnora_desktop_test(verify_task_drafts verify_task_drafts.cpp "${DESKTOP}/taskdrafts.cpp")
add_omnora_desktop_test(verify_task_reply verify_task_reply.cpp "${DESKTOP}/taskreplydecoder.cpp")
add_omnora_desktop_test(verify_task_completion verify_task_completion.cpp
    "${DESKTOP}/taskcompletion.cpp" "${DESKTOP}/taskresultoutputs.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_task_worker_lifecycle verify_task_worker_lifecycle.cpp "${DESKTOP}/taskworkerlifecycle.cpp")
add_omnora_desktop_test(verify_task_retry_claim verify_task_retry_claim.cpp
    "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_task_commit_gap verify_task_commit_gap.cpp
    "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp"
    "${DESKTOP}/taskworkerlifecycle.cpp" "${DESKTOP}/workerprocess.cpp")
set_tests_properties(verify_task_commit_gap PROPERTIES WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}/worker" TIMEOUT 60)
add_omnora_desktop_test(verify_worker_tree verify_worker_tree.cpp "${DESKTOP}/workerprocess.cpp")
set_tests_properties(verify_worker_tree PROPERTIES TIMEOUT 40)
add_subdirectory(library-comparison)
add_omnora_desktop_test(verify_library_input_receipt verify_library_input_receipt.cpp
    "${DESKTOP}/projectcatalog.cpp" "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp")
add_omnora_desktop_test(verify_library_member_removal verify_library_member_removal.cpp
    "${DESKTOP}/projectcatalog.cpp" "${DESKTOP}/taskstore.cpp" "${DESKTOP}/committedoutput.cpp")

add_omnora_desktop_test(verify_desktop_wallpaper verify_desktop_wallpaper.cpp "${DESKTOP}/desktopwallpaper.cpp")
target_link_libraries(verify_desktop_wallpaper PRIVATE Qt6::Gui)
if(WIN32)
    target_link_libraries(verify_desktop_wallpaper PRIVATE user32)
endif()

# No system clipboard access under CTest. Use --system on a dedicated desktop.
add_omnora_desktop_test(verify_clipboard_text verify_clipboard_text.cpp)
target_link_libraries(verify_clipboard_text PRIVATE Qt6::Gui)

add_omnora_desktop_test(verify_app_update verify_app_update.cpp
    "${DESKTOP}/appupdate.cpp" "${DESKTOP}/engineregistry.cpp" "${DESKTOP}/workerprocess.cpp")
# This fixture starts the real download worker; both ends must use the
# current product version, and the synthetic release must always be newer.
math(EXPR next_omnora_patch "${PROJECT_VERSION_PATCH} + 1")
target_compile_definitions(verify_app_update PRIVATE
    TEST_OMNORA_CURRENT="${PROJECT_VERSION}"
    TEST_OMNORA_NEWER="${PROJECT_VERSION_MAJOR}.${PROJECT_VERSION_MINOR}.${next_omnora_patch}")
target_link_libraries(verify_app_update PRIVATE Qt6::Gui)
set_tests_properties(verify_app_update PROPERTIES TIMEOUT 35)

add_omnora_desktop_test(verify_tool_help_registry verify_tool_help_registry.cpp
    "${DESKTOP}/toolhelpregistry.cpp")
qt_add_resources(verify_tool_help_registry "tool_help_fixture"
    PREFIX "/" BASE "${PROJECT_SOURCE_DIR}/worker/formabox" FILES ${OMNORA_HELP_CONTENT})

add_omnora_desktop_test(verify_help_search verify_help_search.cpp
    "${DESKTOP}/toolhelpsearch.cpp" "${DESKTOP}/toolhelpregistry.cpp")
qt_add_resources(verify_help_search "tool_help_search_fixture"
    PREFIX "/" BASE "${PROJECT_SOURCE_DIR}/worker/formabox" FILES ${OMNORA_HELP_CONTENT})

add_omnora_desktop_test(verify_viewer_search_report verify_viewer_search_report.cpp
    "${DESKTOP}/viewersearchreport.cpp" "${DESKTOP}/documentviewerservice.cpp"
    "${DESKTOP}/inspectionrunner.cpp" "${DESKTOP}/workerprocess.cpp" "${DESKTOP}/reportexports.cpp")
set_tests_properties(verify_viewer_search_report PROPERTIES TIMEOUT 35)

add_omnora_desktop_test(verify_task_document_results verify_task_document_results.cpp
    "${DESKTOP}/taskresultoutputs.cpp" "${DESKTOP}/committedoutput.cpp")
qt_add_resources(verify_task_document_results "document_formats_fixture"
    PREFIX "/" BASE "${PROJECT_SOURCE_DIR}/worker/formabox"
    FILES "${PROJECT_SOURCE_DIR}/worker/formabox/viewer_formats.json")

add_omnora_desktop_test(verify_task_result_pairs verify_task_result_pairs.cpp
    "${DESKTOP}/taskresultpairs.cpp" "${DESKTOP}/taskresultoutputs.cpp" "${DESKTOP}/committedoutput.cpp")
qt_add_resources(verify_task_result_pairs "document_pair_formats_fixture"
    PREFIX "/" BASE "${PROJECT_SOURCE_DIR}/worker/formabox"
    FILES "${PROJECT_SOURCE_DIR}/worker/formabox/viewer_formats.json")

add_omnora_desktop_test(verify_folder_intake verify_folder_intake.cpp
    "${DESKTOP}/folderintakeservice.cpp" "${DESKTOP}/folderintakeservice.h")
set_tests_properties(verify_folder_intake PROPERTIES TIMEOUT 90)

add_omnora_desktop_test(verify_task_feedback verify_task_feedback.cpp)
