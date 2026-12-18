/* Generated from libpayback3.so 3.0.3 (arm64-v8a) prologues.  SPDX-License-Identifier: MIT */
/* Each o_<name> runs the 4 instructions the hook overwrote, then jumps to target+16. */
    .text
    .p2align 2
    .globl o_draw
    .hidden o_draw
    .type o_draw, %function
o_draw:
    .inst 0x6db63bef
    .inst 0x6d0133ed
    .inst 0x6d022beb
    .inst 0x6d0323e9
    adrp x16, g_cont_draw
    ldr x16, [x16, :lo12:g_cont_draw]
    br x16
    .size o_draw, .-o_draw

    .globl o_measure
    .hidden o_measure
    .type o_measure, %function
o_measure:
    .inst 0xfc1a0fe8
    .inst 0xa900fbfd
    .inst 0xf9000ffc
    .inst 0xa90267fa
    adrp x16, g_cont_measure
    ldr x16, [x16, :lo12:g_cont_measure]
    br x16
    .size o_measure, .-o_measure

    .globl o_measure_n
    .hidden o_measure_n
    .type o_measure_n, %function
o_measure_n:
    .inst 0xfc1a0fe8
    .inst 0xa900fbfd
    .inst 0xf9000ffc
    .inst 0xa90267fa
    adrp x16, g_cont_measure_n
    ldr x16, [x16, :lo12:g_cont_measure_n]
    br x16
    .size o_measure_n, .-o_measure_n

    .globl o_draw2
    .hidden o_draw2
    .type o_draw2, %function
o_draw2:
    .inst 0xfc160fee
    .inst 0x6d0133ed
    .inst 0x6d022beb
    .inst 0x6d0323e9
    adrp x16, g_cont_draw2
    ldr x16, [x16, :lo12:g_cont_draw2]
    br x16
    .size o_draw2, .-o_draw2

    .globl o_playsound
    .hidden o_playsound
    .type o_playsound, %function
o_playsound:
    .inst 0xa9bd7bfd
    .inst 0xf9000bf5
    .inst 0xa9024ff4
    .inst 0x910003fd
    adrp x16, g_cont_playsound
    ldr x16, [x16, :lo12:g_cont_playsound]
    br x16
    .size o_playsound, .-o_playsound

    .globl o_addsound
    .hidden o_addsound
    .type o_addsound, %function
o_addsound:
    .inst 0xfc1a0fe8
    .inst 0xa900fbfd
    .inst 0xf9000ffb
    .inst 0xa90267fa
    adrp x16, g_cont_addsound
    ldr x16, [x16, :lo12:g_cont_addsound]
    br x16
    .size o_addsound, .-o_addsound

    .data
    .p2align 3
    .globl g_cont_draw
    .hidden g_cont_draw
g_cont_draw: .quad 0
    .globl g_cont_measure
    .hidden g_cont_measure
g_cont_measure: .quad 0
    .globl g_cont_measure_n
    .hidden g_cont_measure_n
g_cont_measure_n: .quad 0
    .globl g_cont_draw2
    .hidden g_cont_draw2
g_cont_draw2: .quad 0
    .globl g_cont_playsound
    .hidden g_cont_playsound
g_cont_playsound: .quad 0
    .globl g_cont_addsound
    .hidden g_cont_addsound
g_cont_addsound: .quad 0
    .section .note.GNU-stack,"",%progbits
