# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(apollo_xen_domc)

set(APOLLO_XEN_SOURCE "${CMAKE_CURRENT_SOURCE_DIR}/../xen" CACHE PATH
    "Xen source used to build the Apollo hypervisor")
target_include_directories(app PRIVATE "${APOLLO_XEN_SOURCE}/xen/include")
target_compile_definitions(app PRIVATE __XEN_TOOLS__)
set(APOLLO_LIBFDT_SOURCE "" CACHE PATH "libfdt directory from pinned zephyr-xenlib")
target_include_directories(app PRIVATE "${APOLLO_LIBFDT_SOURCE}")
target_sources(app PRIVATE src/main.c src/entry.S src/inventory.c src/boot.c src/monitor.c src/shell.c
  "${APOLLO_LIBFDT_SOURCE}/fdt.c" "${APOLLO_LIBFDT_SOURCE}/fdt_ro.c"
  "${APOLLO_LIBFDT_SOURCE}/fdt_check.c")
target_link_options(app PUBLIC -Wl,--wrap=__start)

set(APOLLO_TINYCRYPT_SOURCE "" CACHE PATH "TinyCrypt pinned by Zephyr's west manifest")
set(APOLLO_RECOVERY_PUBLIC_KEY "" CACHE FILEPATH "Raw P-256 x||y verification key")
file(SIZE "${APOLLO_RECOVERY_PUBLIC_KEY}" key_size)
if(NOT key_size EQUAL 64)
  message(FATAL_ERROR "The Apollo recovery P-256 public key must contain 64 bytes")
endif()
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${APOLLO_RECOVERY_PUBLIC_KEY}")
file(READ "${APOLLO_RECOVERY_PUBLIC_KEY}" key_hex HEX)
string(REGEX REPLACE "(..)" "0x\\1," key_bytes "${key_hex}")
configure_file(src/apollo-recovery-key.h.in apollo-recovery-key.h @ONLY)
target_include_directories(app PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${APOLLO_TINYCRYPT_SOURCE}/lib/include")
target_sources(app PRIVATE src/recovery.c
  "${APOLLO_TINYCRYPT_SOURCE}/lib/source/sha256.c" "${APOLLO_TINYCRYPT_SOURCE}/lib/source/utils.c"
  "${APOLLO_TINYCRYPT_SOURCE}/lib/source/ecc.c" "${APOLLO_TINYCRYPT_SOURCE}/lib/source/ecc_dsa.c")

target_sources(app PRIVATE src/store_tree.c src/store_ring.c src/store_policy.c src/device_model.c)
target_sources(app PRIVATE src/guest_build.c src/guest_fdt.c src/guest_console.c
  src/lifecycle.c src/health.c "${APOLLO_LIBFDT_SOURCE}/fdt_rw.c" "${APOLLO_LIBFDT_SOURCE}/fdt_wip.c")
