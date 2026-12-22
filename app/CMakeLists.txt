cmake_minimum_required(VERSION 3.21)

# The app and the plugin are one project, with one version.
set(manifest ${CMAKE_CURRENT_SOURCE_DIR}/../manifest.json)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${manifest})
file(READ ${manifest} manifest_text)
string(JSON version GET ${manifest_text} version)
project(agent-scheduler-app VERSION ${version} LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

find_package(Qt6 REQUIRED COMPONENTS Core Gui Network Qml Quick QuickControls2 DBus Test)

# Everything but main.cpp, shared by the app and the tests, so each source
# compiles once and a new file in src/ needs no line here.
file(GLOB agent-scheduler-app_sources CONFIGURE_DEPENDS src/*.cpp src/*.h)
list(REMOVE_ITEM agent-scheduler-app_sources ${CMAKE_SOURCE_DIR}/src/main.cpp)
add_library(agent-scheduler-app_core STATIC ${agent-scheduler-app_sources})
target_include_directories(agent-scheduler-app_core PUBLIC src)
target_link_libraries(agent-scheduler-app_core PUBLIC
  Qt6::Core Qt6::Gui Qt6::Network Qt6::Qml Qt6::Quick Qt6::QuickControls2 Qt6::DBus)
target_compile_options(agent-scheduler-app_core PUBLIC -Wall -Wextra)

add_executable(agent-scheduler-app src/main.cpp src/resources.qrc)
target_link_libraries(agent-scheduler-app PRIVATE agent-scheduler-app_core)
target_compile_definitions(agent-scheduler-app PRIVATE APP_VERSION="${PROJECT_VERSION}")

# The tests load the real Main.qml, so they carry the resources too.
enable_testing()
add_executable(agent-scheduler-app_tests tests/agent-scheduler-app_tests.cpp src/resources.qrc)
target_link_libraries(agent-scheduler-app_tests PRIVATE agent-scheduler-app_core Qt6::Test)
add_test(NAME agent-scheduler-app_tests COMMAND agent-scheduler-app_tests)
set_tests_properties(agent-scheduler-app_tests PROPERTIES ENVIRONMENT QT_QPA_PLATFORM=offscreen)
# Once more west of UTC, where a day taken for midnight UTC is the day before.
add_test(NAME days-west-of-utc COMMAND agent-scheduler-app_tests laysOutTheWeek namesTheDays)
set_tests_properties(days-west-of-utc PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;TZ=EST5")
# One test runs the app itself.
add_dependencies(agent-scheduler-app_tests agent-scheduler-app)

# bin/install puts these in ~/.local; a package would install them under /usr.
include(GNUInstallDirs)
install(TARGETS agent-scheduler-app RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(FILES share/agent-scheduler-app.desktop DESTINATION ${CMAKE_INSTALL_DATADIR}/applications)
install(FILES share/agent-scheduler-app.svg DESTINATION ${CMAKE_INSTALL_DATADIR}/icons/hicolor/scalable/apps)
install(FILES ../LICENSE DESTINATION ${CMAKE_INSTALL_DATADIR}/licenses/agent-scheduler-app)
