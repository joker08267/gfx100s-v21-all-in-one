/* SPDX-License-Identifier: GPL-2.0-only */
resume = 0x0229f80c;
resume_dispatch = 0x02306b30;
resume_scaled = 0x022f7ca4;
resume_returned = 0x02306e8c;
previous = 0x0229f8e8;
center = 0x0229f96c;
SECTIONS {
  .core 0x03eb8be4 : { *(.core) *(.text*) }
  .rsz 0x03eba5a8 : { *(.rsz) }
  .guard 0x03eba670 : { *(.guard) }
  .tail 0x03ebad08 : { *(.tail) }
  /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
