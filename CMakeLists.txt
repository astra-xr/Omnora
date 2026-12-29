cmake_minimum_required(VERSION 3.21)
project(Omnora VERSION 3.1.3 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(WIN32)
    enable_language(RC)
    # The Windows loader looks beside Omnora.exe for the deployed Qt DLLs.
    set(CMAKE_INSTALL_BINDIR ".")
    add_executable(OmnoraLauncher WIN32 desktop/launcher_win.cpp)
    set(OMNORA_LAUNCHER_DIR "dist" CACHE STRING "Application directory relative to the Windows launcher")
    target_compile_definitions(OmnoraLauncher PRIVATE OMNORA_LAUNCHER_DIR=L"${OMNORA_LAUNCHER_DIR}")
    add_executable(OmnoraInstallTransaction packaging/windows/installtransaction_win.cpp)
    add_executable(OmnoraNativeSetup WIN32 packaging/windows/native_setup_win.cpp packaging/windows/installtransaction_win.cpp)
    target_compile_definitions(OmnoraNativeSetup PRIVATE OMNORA_NATIVE_SETUP OMNORA_VERSION="${PROJECT_VERSION}")
    target_link_libraries(OmnoraNativeSetup PRIVATE advapi32 shell32 ole32 user32 uuid)
    set_target_properties(OmnoraNativeSetup PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/installer/$<CONFIG>")
    add_executable(OmnoraOcrSandbox desktop/ocrsandbox_win.cpp)
    target_link_libraries(OmnoraOcrSandbox PRIVATE advapi32 ole32 userenv ws2_32)
    add_executable(OmnoraExtensionIsolation desktop/extensionisolation_win.cpp)
    target_link_libraries(OmnoraExtensionIsolation PRIVATE advapi32 ole32 userenv ws2_32)
    add_executable(OmnoraExtensionProbe desktop/extensionisolation_probe_win.cpp)
    target_link_libraries(OmnoraExtensionProbe PRIVATE kernel32)
    add_dependencies(OmnoraExtensionIsolation OmnoraExtensionProbe)
    install(TARGETS OmnoraOcrSandbox OmnoraExtensionIsolation OmnoraExtensionProbe RUNTIME DESTINATION .)
    target_link_libraries(OmnoraInstallTransaction PRIVATE advapi32)
    set_target_properties(OmnoraInstallTransaction PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/installer/$<CONFIG>")
    set_target_properties(OmnoraLauncher PROPERTIES
        OUTPUT_NAME Omnora
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/launcher/$<CONFIG>")
    target_link_libraries(OmnoraLauncher PRIVATE user32)
    if(MSVC)
        target_compile_options(OmnoraLauncher PRIVATE /utf-8)
        target_compile_options(OmnoraNativeSetup PRIVATE /utf-8)
        set_property(TARGET OmnoraNativeSetup PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        set_property(TARGET OmnoraLauncher PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        set_property(TARGET OmnoraInstallTransaction PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        set_property(TARGET OmnoraOcrSandbox PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        set_property(TARGET OmnoraExtensionIsolation PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
        set_property(TARGET OmnoraExtensionProbe PROPERTY WIN32_EXECUTABLE TRUE)
        target_compile_options(OmnoraExtensionProbe PRIVATE /GS-)
        target_link_options(OmnoraExtensionProbe PRIVATE /ENTRY:ProbeEntry /NODEFAULTLIB)
    elseif(MINGW)
        target_link_options(OmnoraLauncher PRIVATE -municode -static)
        target_link_options(OmnoraInstallTransaction PRIVATE -municode -static)
        target_link_options(OmnoraOcrSandbox PRIVATE -municode -static)
        target_link_options(OmnoraExtensionIsolation PRIVATE -municode -static)
        target_link_options(OmnoraNativeSetup PRIVATE -municode -static)
    endif()
endif()
find_package(Qt6 6.5 REQUIRED COMPONENTS Quick QuickControls2 Sql Widgets)
qt_standard_project_setup(REQUIRES 6.5)
if(WIN32)
    qt_add_executable(OmnoraCli desktop/cli_main.cpp desktop/engineregistry.cpp desktop/workerprocess.cpp)
    target_link_libraries(OmnoraCli PRIVATE Qt6::Core)
    set_target_properties(OmnoraCli PROPERTIES OUTPUT_NAME omnora-cli)
    install(TARGETS OmnoraCli RUNTIME DESTINATION .)
endif()
qt_add_executable(Omnora WIN32
    desktop/main.cpp
    desktop/qml/visual/LabOptics.cpp desktop/qml/visual/LabOptics.h
    desktop/desktopselftest.h desktop/desktopselftest_helpers.h
    desktop/desktopselftest_ui.cpp desktop/desktopselftest_runtime.cpp desktop/desktopselftest_library.cpp
    desktop/desktopselftest_visual.cpp desktop/desktopselftest_study.cpp desktop/desktopselftest_review.cpp
    desktop/studyreview.cpp desktop/studyreview.h
    desktop/controller.cpp desktop/controller.h desktop/controller_networkmedia.cpp
    desktop/mediahandoff.cpp desktop/networkmedia.cpp desktop/networkmedia.h
    desktop/desktopwallpaper.cpp desktop/desktopwallpaper.h
    desktop/clipboardinput.cpp
    desktop/committedoutput.cpp desktop/committedoutput.h
    desktop/engineregistry.cpp desktop/engineregistry.h
    desktop/documentviewerservice.cpp desktop/documentviewerservice.h desktop/documentformatmatch.h
    desktop/inputassistservice.cpp desktop/inputassistservice.h
    desktop/folderintakeservice.cpp desktop/folderintakeservice.h
    desktop/viewersearchreport.cpp desktop/viewersearchreport.h
    desktop/inspectionrunner.cpp desktop/inspectionrunner.h
    desktop/appupdate.cpp desktop/appupdate.h
    desktop/previewservice.cpp desktop/previewservice.h desktop/outputpath.h
    desktop/taskstore.cpp desktop/taskstore.h
    desktop/desktopselftest_folderintake.cpp
    desktop/desktopselftest_rename.cpp desktop/desktopselftest_drafts.cpp desktop/desktopselftest_viewer.cpp desktop/desktopselftest_inputassist.cpp desktop/desktopselftest_reading.cpp desktop/desktopselftest_help.cpp
    desktop/taskdrafts.cpp desktop/taskdrafts.h
    desktop/toolregistry.cpp desktop/toolregistry.h
    desktop/toolhelpregistry.cpp desktop/toolhelpregistry.h
    desktop/toolhelpsearch.cpp desktop/toolhelpsearch.h
    desktop/workerprocess.cpp desktop/workerprocess.h
    desktop/workflowsamples.cpp desktop/workflowsamples.h
    desktop/taskhistoryreview.cpp desktop/taskhistoryreview.h desktop/reportexports.cpp desktop/reportexports.h
    desktop/jobpreflight.cpp desktop/jobpreflight.h desktop/queuepolicy.cpp desktop/queuepolicy.h
    desktop/taskreplydecoder.cpp desktop/taskreplydecoder.h
    desktop/taskcompletion.cpp desktop/taskcompletion.h desktop/taskresultoutputs.cpp desktop/taskresultoutputs.h
    desktop/taskresultpairs.cpp desktop/taskresultpairs.h
    desktop/taskworkerlifecycle.cpp desktop/taskworkerlifecycle.h)
# The QML module also occupies a build directory named Omnora. On
# platforms without an executable suffix, keep the binary beside it.
if(NOT WIN32 AND NOT CMAKE_RUNTIME_OUTPUT_DIRECTORY)
    set_target_properties(Omnora PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/bin")
endif()
set(branding_dir "${CMAKE_CURRENT_SOURCE_DIR}/desktop/assets")
qt_add_resources(Omnora "branding"
    PREFIX "/branding"
    BASE "${branding_dir}"
    FILES "${branding_dir}/formabox.png")
if(WIN32)
    target_sources(Omnora PRIVATE desktop/windowframe_win.cpp desktop/windowframe_win.h)
    target_link_libraries(Omnora PRIVATE dwmapi comctl32 user32 psapi)
    set(icon_resource "${CMAKE_CURRENT_BINARY_DIR}/formabox.rc")
    configure_file("${branding_dir}/formabox.rc" "${icon_resource}" @ONLY)
    set_source_files_properties("${icon_resource}" PROPERTIES
        OBJECT_DEPENDS "${branding_dir}/formabox.ico")
    foreach(target Omnora OmnoraCli OmnoraLauncher OmnoraNativeSetup OmnoraOcrSandbox OmnoraExtensionIsolation OmnoraExtensionProbe)
        target_sources(${target} PRIVATE "${icon_resource}")
        target_include_directories(${target} PRIVATE "$<$<COMPILE_LANGUAGE:RC>:${branding_dir}>")
    endforeach()
endif()
target_sources(Omnora PRIVATE desktop/projectcatalog.cpp desktop/projectcatalog.h)
target_sources(Omnora PRIVATE desktop/librarycomparison.cpp desktop/librarycomparison.h)
target_sources(Omnora PRIVATE desktop/extensionstore.cpp desktop/extensionstore.h)
target_sources(Omnora PRIVATE desktop/flowschedule.cpp desktop/flowschedule.h)
qt_add_resources(Omnora "flow_templates" PREFIX "/" BASE "${CMAKE_CURRENT_SOURCE_DIR}/worker/formabox"
    FILES "${CMAKE_CURRENT_SOURCE_DIR}/worker/formabox/flow_templates.json")
qt_add_resources(Omnora "viewer_formats" PREFIX "/" BASE "${CMAKE_CURRENT_SOURCE_DIR}/worker/formabox"
    FILES "${CMAKE_CURRENT_SOURCE_DIR}/worker/formabox/viewer_formats.json")
file(GLOB OMNORA_HELP_CONTENT CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/worker/formabox/help/*/*.json")
qt_add_resources(Omnora "tool_help" PREFIX "/" BASE "${CMAKE_CURRENT_SOURCE_DIR}/worker/formabox"
    FILES ${OMNORA_HELP_CONTENT})
include(engines/shiguang/build.cmake)
include(engines/workspaces/build.cmake)
qt_add_resources(Omnora shiguang_icon PREFIX "/modules/Shiguang"
    BASE "engines/shiguang/ui" FILES "engines/shiguang/ui/logo.svg")
set(omnora_qml MediaHandoff.qml WorkWindowPage.qml NetworkMediaPage.qml Main.qml Theme.qml LineIcon.qml SurfaceDialog.qml SurfaceMenu.qml CommandPalette.qml ToolSearch.js ToolNavigation.js AllToolsState.js AllToolsCatalogPane.qml AllToolsCanvas.qml TaskList.qml TaskRowsModel.qml ErrorFeedback.qml TaskFeedbackReceipt.qml FlowNodeIssuePager.qml TaskFeedback.js AppearanceSettings.qml UpdateSettings.qml FileDrop.qml
    TaskDraftDialog.qml ToolHelp.qml ToolHelpButton.qml ToolHelpTip.qml ToolParameterEditor.qml ToolHelpData.js
    HelpCenter.qml HelpCenterResults.qml HelpCenterArticle.qml WorkspaceInputFilter.qml WorkspaceInputFilter.js InputBatchReview.qml ManualInputPicker.qml WorkspaceIntakeBatch.js
    InputOrderReview.qml WorkspaceInputOrder.js FolderContentsReview.qml FolderContentsPlan.js
    GlowButton.qml PdfWorkbench.qml EngineSettings.qml TaskResults.qml ResultInputReview.qml LibraryInputReview.qml TaskComparison.qml TaskHistory.qml RenamePreview.qml RenameReviewList.qml StudioPreview.qml
    Favorites.qml ImageWorkbench.qml ImageComparePane.qml PdfReader.qml PdfReaderPageJump.qml PdfReaderNavigation.js PdfDraftSnapshot.js PdfSearchScopeDialog.qml PdfPageSubsetDialog.qml PdfPageSelection.js PdfReadingPage.qml ToolWorkspace.qml MediaStudio.qml
    DocumentViewer.qml ViewerText.qml ViewerTable.qml ViewerTools.js ViewerSession.qml ViewerSession.js ViewerHistory.js ViewerMarks.qml ViewerMarks.js
    ViewerCollectionSearch.qml ViewerCollection.js ViewerCollectionSummary.qml ViewerTextCompare.qml ViewerCompare.js
    InputAssistance.qml InputAssistRules.js CsvColumnGuide.qml CsvColumnChoices.js PdfSpreadGuide.qml
    ViewerChoice.qml ViewerEmptyState.qml ViewerOutline.qml ViewerReadOptions.qml ViewerSearchBar.qml ViewerSemantic.qml
    DocumentStudio.qml ProjectWorkbench.qml LibraryWorkbench.qml LibraryMemberList.qml StudyArchive.qml StudyArchiveHistory.js StudyReview.qml LibraryReferenceCheck.qml LibraryMemberRemoval.qml SearchHitList.qml CollectionStudio.qml FlowEditor.qml FlowPreview.qml FlowPreviewReview.js FlowRules.qml
    ExtensionManager.qml NativeExtensionManager.qml NativePluginCatalog.qml ImagePrivacy.qml
    visual/LabMaterial.qml visual/ProductionVisuals.qml visual/ProductionSurface.qml
    visual/ElasticLens.qml visual/GlassSurface.qml GlassDialogButtons.qml visual/ProductionTabTray.qml)
set_source_files_properties(desktop/qml/Theme.qml PROPERTIES QT_QML_SINGLETON_TYPE TRUE)
foreach(qml IN LISTS omnora_qml)
    set_source_files_properties("desktop/qml/${qml}" PROPERTIES QT_RESOURCE_ALIAS "${qml}")
endforeach()
list(TRANSFORM omnora_qml PREPEND "desktop/qml/")
if(Qt6_VERSION VERSION_GREATER_EQUAL 6.8)
    qt_policy(SET QTP0004 NEW)
endif()
qt_add_qml_module(Omnora URI Omnora VERSION 1.0 QML_FILES ${omnora_qml})
target_link_libraries(Omnora PRIVATE Qt6::Quick Qt6::QuickControls2 Qt6::Sql Qt6::Widgets)
target_compile_definitions(Omnora PRIVATE OMNORA_VERSION="${PROJECT_VERSION}")
if(MSVC)
    target_compile_options(Omnora PRIVATE /utf-8)
endif()
install(TARGETS Omnora RUNTIME DESTINATION . BUNDLE DESTINATION .)
install(DIRECTORY worker/formabox DESTINATION worker PATTERN "__pycache__" EXCLUDE)
if(WIN32 AND Qt6_VERSION VERSION_GREATER_EQUAL 6.8)
    set(deploy_options DEPLOY_TOOL_OPTIONS --no-opengl-sw --no-system-d3d-compiler
        --no-system-dxc-compiler --no-compiler-runtime)
endif()
qt_generate_deploy_qml_app_script(TARGET Omnora OUTPUT_SCRIPT deploy_script
    NO_UNSUPPORTED_PLATFORM_ERROR ${deploy_options})
install(SCRIPT ${deploy_script})

option(OMNORA_BUILD_TESTS "Build focused desktop regression tests (not installed)" OFF)
if(OMNORA_BUILD_TESTS)
    enable_testing()
    add_subdirectory(tests)
endif()
