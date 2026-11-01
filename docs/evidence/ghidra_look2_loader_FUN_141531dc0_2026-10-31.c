
/* WARNING: Function: __security_check_cookie replaced with injection: security_check_cookie */
/* WARNING: Type propagation algorithm not settling */
/* WARNING: Globals starting with '_' overlap smaller symbols at the same address */

void FUN_141531dc0(longlong param_1,longlong param_2,longlong *param_3,longlong *param_4)

{
  longlong lVar1;
  undefined8 *puVar2;
  undefined8 uVar3;
  bool bVar4;
  longlong *plVar5;
  ushort uVar6;
  ulonglong uVar7;
  code *pcVar8;
  char *pcVar9;
  longlong lVar10;
  uint *puVar11;
  ushort uVar12;
  int iVar13;
  int iVar14;
  ulonglong *puVar15;
  uint uVar16;
  ulonglong uVar17;
  undefined1 (*pauVar18) [16];
  byte bVar19;
  ulonglong uVar20;
  uint *puVar21;
  uint uVar22;
  ulonglong uVar23;
  longlong lVar24;
  longlong lVar25;
  longlong *plVar26;
  undefined1 (*pauVar27) [16];
  undefined1 auVar28 [16];
  undefined1 auVar29 [16];
  float fVar30;
  undefined1 auStack_4d8 [32];
  int local_4b8;
  undefined8 local_4b0;
  int local_4a8;
  uint local_498;
  uint local_494;
  uint local_490;
  longlong *local_488;
  longlong local_480;
  longlong local_478;
  uint *local_470;
  longlong local_468;
  longlong *local_460;
  undefined8 local_458;
  undefined4 uStack_450;
  undefined4 uStack_44c;
  undefined1 local_448 [16];
  longlong local_438;
  undefined1 local_430 [16];
  longlong local_420;
  undefined **local_418;
  undefined8 local_410;
  undefined8 local_408;
  undefined1 local_400;
  longlong local_2f8 [54];
  undefined8 local_148 [28];
  ulonglong local_68;
  
  local_68 = DAT_143889238 ^ (ulonglong)auStack_4d8;
  *(int *)(param_2 + 0x18) = *(int *)(param_2 + 0x18) + 1;
  local_490 = 0;
  fVar30 = DAT_142af962c;
  local_488 = param_3;
  local_480 = param_2;
  local_468 = param_1;
  local_460 = param_4;
  if ((int)param_4[1] == 0) {
    *(int *)(param_2 + 0x18) = *(int *)(param_2 + 0x18) + -1;
  }
  else {
    do {
      lVar1 = *(longlong *)(*param_4 + (ulonglong)local_490 * 8);
      if (lVar1 != 0) {
        if (*(int *)(lVar1 + 8) == 0) {
          if (*(longlong *)(lVar1 + -8) == -0xd21fcf18eb4414a) {
            if ((*(longlong *)(lVar1 + 0x18) != 0) &&
               (*(longlong *)(lVar1 + 0x18) != 0x3c0d17bad169557b)) {
              bVar4 = false;
              local_448 = (undefined1  [16])0x0;
              local_438 = 0;
              FUN_141351c70(local_448,*(undefined8 *)(lVar1 + 0x18));
              FUN_1413520a0(local_448,&local_438);
              if (local_438 == 0) {
                bVar4 = true;
                if ((*(uint *)(param_1 + 0x50) & 0x1fffffff) + *(int *)(param_1 + 0x54) < 0x40) {
                  iVar13 = *(int *)(param_1 + 0x54) + 1;
                  *(int *)(param_1 + 0x54) = iVar13;
                  *(undefined8 *)((ulonglong)(0x40 - iVar13) * 0x220 + 0x240 + param_1) =
                       *(undefined8 *)(lVar1 + 0x18);
                }
              }
              if ((*(uint *)(param_1 + 0x50) & 0x1fffffff) + *(int *)(param_1 + 0x54) == 0x40) {
                FUN_14156eee0(
                             "Too many meshes in look -- ask the programmers to increase ResolvedLook::kMaxMeshes.\n"
                             );
                bVar4 = true;
              }
              param_2 = local_480;
              if (!bVar4) {
                pauVar27 = (undefined1 (*) [16])
                           ((ulonglong)(*(uint *)(param_1 + 0x50) & 0x1fffffff) * 0x220 + 0x90 +
                           param_1);
                *pauVar27 = local_448;
                *(longlong *)pauVar27[1] = local_438;
                *(undefined8 *)pauVar27[0x1b] = *(undefined8 *)(lVar1 + 0x18);
                uVar20 = 0;
                *(undefined4 *)(pauVar27[0x1b] + 0xc) = 0;
                if ((*(longlong *)(*(int **)(lVar1 + 0x20) + 2) != 0) &&
                   (iVar13 = **(int **)(lVar1 + 0x20), 1 < iVar13)) {
                  iVar13 = iVar13 / 2;
                  iVar14 = 4;
                  if (iVar13 < 4) {
                    iVar14 = iVar13;
                  }
                  lVar24 = (longlong)iVar14;
                  if (0 < iVar14) {
                    pauVar18 = pauVar27 + 0x1c;
                    uVar17 = uVar20;
                    do {
                      *(undefined8 *)*pauVar18 =
                           *(undefined8 *)(uVar17 + *(longlong *)(*(longlong *)(lVar1 + 0x20) + 8));
                      uStack_44c = 7;
                      local_458 = *(undefined8 *)
                                   (*(longlong *)(*(longlong *)(lVar1 + 0x20) + 8) + 8 + uVar17);
                      auVar28._8_4_ = uStack_450;
                      auVar28._0_8_ = local_458;
                      auVar28._12_4_ = 7;
                      *(undefined1 (*) [16])(pauVar27[0x1e] + uVar17) = auVar28;
                      pauVar18 = (undefined1 (*) [16])(*pauVar18 + 8);
                      uVar17 = uVar17 + 0x10;
                      lVar24 = lVar24 + -1;
                    } while (lVar24 != 0);
                  }
                }
                uVar16 = *(uint *)(param_1 + 0x50) & 0x3f;
                uVar23 = (ulonglong)((*(uint *)(param_1 + 0x50) & 0x1fffffff) >> 6);
                uVar17 = *(ulonglong *)(param_1 + 0x8890 + uVar23 * 8);
                uVar7 = uVar17 & ~(1L << uVar16);
                if (*(char *)(lVar1 + 0x48) != '\0') {
                  uVar7 = uVar17 | 1L << uVar16;
                }
                *(ulonglong *)(param_1 + 0x8890 + uVar23 * 8) = uVar7;
                uVar16 = *(uint *)(param_1 + 0x50) & 0x3f;
                uVar23 = (ulonglong)((*(uint *)(param_1 + 0x50) & 0x1fffffff) >> 6);
                uVar17 = *(ulonglong *)(param_1 + 0x8898 + uVar23 * 8);
                uVar7 = uVar17 & ~(1L << uVar16);
                if (*(char *)(lVar1 + 0x4c) != '\0') {
                  uVar7 = uVar17 | 1L << uVar16;
                }
                *(ulonglong *)(param_1 + 0x8898 + uVar23 * 8) = uVar7;
                uVar16 = *(uint *)(param_1 + 0x50) & 0x3f;
                uVar23 = (ulonglong)((*(uint *)(param_1 + 0x50) & 0x1fffffff) >> 6);
                uVar17 = *(ulonglong *)(param_1 + 0x88a0 + uVar23 * 8);
                uVar7 = uVar17 & ~(1L << uVar16);
                if (*(char *)(lVar1 + 0x4f) != '\0') {
                  uVar7 = uVar17 | 1L << uVar16;
                }
                *(ulonglong *)(param_1 + 0x88a0 + uVar23 * 8) = uVar7;
                uVar12 = (ushort)(*(char *)(lVar1 + 0x4d) != '\0');
                uVar6 = uVar12 | 2;
                if (*(char *)(lVar1 + 0x4e) == '\0') {
                  uVar6 = uVar12;
                }
                uVar12 = uVar6 | 4;
                if (*(char *)(lVar1 + 0x28) == '\0') {
                  uVar12 = uVar6;
                }
                uVar6 = uVar12 | 8;
                if (*(char *)(lVar1 + 0x29) == '\0') {
                  uVar6 = uVar12;
                }
                *(ushort *)(pauVar27[1] + 8) = uVar6;
                pauVar27[1][0xb] = 0;
                *(undefined4 *)(pauVar27[0x1b] + 8) = *(undefined4 *)(lVar1 + 0x54);
                local_418 = &PTR_FUN_142afb4e8;
                local_410 = 0x100;
                local_400 = 0;
                local_408 = 0;
                if ((*(uint **)(lVar1 + 0x30) != (uint *)0x0) &&
                   (uVar16 = **(uint **)(lVar1 + 0x30), 0 < (int)uVar16)) {
                  if (4 < uVar16) {
                    uVar16 = 4;
                  }
                  bVar19 = 1;
                  param_3 = local_488;
                  if (uVar16 != 0) {
                    pauVar18 = (undefined1 (*) [16])(pauVar27[1] + 0xc);
                    plVar26 = local_488;
                    uVar17 = uVar20;
                    do {
                      uVar23 = 0;
                      lVar24 = *(longlong *)
                                (*(longlong *)(*(longlong *)(lVar1 + 0x30) + 8) + uVar20 * 8);
                      uVar22 = 0;
                      uVar7 = uVar23;
                      plVar5 = plVar26;
                      if (0 < (longlong)(int)*plVar26) {
                        do {
                          uVar22 = (uint)uVar7;
                          if (plVar5[1] == lVar24) break;
                          uVar22 = uVar22 + 1;
                          uVar23 = uVar23 + 1;
                          uVar7 = (ulonglong)uVar22;
                          plVar5 = plVar5 + 1;
                        } while ((longlong)uVar23 < (longlong)(int)*plVar26);
                      }
                      pauVar27[1][0xb] = pauVar27[1][0xb] | bVar19;
                      auVar28 = _DAT_142af96e0;
                      if ((int)uVar22 < (int)*plVar26) {
                        auVar28 = *(undefined1 (*) [16])(plVar26 + uVar23 * 2 + 0x81);
                      }
                      *pauVar18 = auVar28;
                      *(longlong *)(pauVar27[6] + uVar20 * 8) = lVar24;
                      if (DAT_148d37840 != '\0') {
                        local_4a8 = (int)(fVar30 * *(float *)(*pauVar18 + 8));
                        local_4b8 = (int)(fVar30 * *(float *)*pauVar18);
                        local_4b0 = CONCAT44(local_4b0._4_4_,
                                             (int)(fVar30 * *(float *)(*pauVar18 + 4)));
                        FUN_140295ce0(&local_418," diffuseTint%d: %s (%d,%d,%d)",uVar17,
                                      &DAT_142afb490);
                        plVar26 = local_488;
                      }
                      uVar17 = (ulonglong)((int)uVar17 + 1);
                      uVar20 = uVar20 + 1;
                      pauVar18 = pauVar18 + 1;
                      bVar19 = bVar19 * '\x02';
                      param_3 = local_488;
                    } while ((longlong)uVar20 < (longlong)(ulonglong)uVar16);
                  }
                }
                lVar24 = 0;
                *(undefined4 *)pauVar27[8] = 0;
                uVar16 = *(uint *)(lVar1 + 0x40);
                if (uVar16 != 0) {
                  if (4 < uVar16) {
                    uVar16 = 4;
                  }
                  if (0 < (int)uVar16) {
                    do {
                      uVar20 = 0;
                      puVar2 = *(undefined8 **)(*(longlong *)(lVar1 + 0x38) + lVar24 * 8);
                      if (puVar2 != (undefined8 *)0x0) {
                        lVar10 = puVar2[1];
                        uVar22 = 0;
                        uVar17 = uVar20;
                        plVar26 = param_3;
                        if (0 < (longlong)(int)*param_3) {
                          do {
                            uVar22 = (uint)uVar17;
                            if (plVar26[1] == lVar10) break;
                            uVar22 = uVar22 + 1;
                            uVar20 = uVar20 + 1;
                            uVar17 = (ulonglong)uVar22;
                            plVar26 = plVar26 + 1;
                          } while ((longlong)uVar20 < (longlong)(int)*param_3);
                        }
                        lVar25 = (longlong)*(int *)pauVar27[8];
                        *(undefined8 *)pauVar27[lVar25 + 0xd] = *puVar2;
                        *(longlong *)(pauVar27[lVar25 + 0xd] + 8) = lVar10;
                        if ((int)uVar22 < (int)*param_3) {
                          puVar15 = (ulonglong *)(param_3 + (longlong)(int)uVar22 * 2 + 0x81);
                        }
                        else {
                          puVar15 = &DAT_1436037b8;
                        }
                        auVar29._8_8_ = 0;
                        auVar29._0_8_ = *puVar15;
                        auVar28 = vinsertps_avx(auVar29,ZEXT416((uint)puVar15[1]),0x20);
                        auVar28 = vinsertps_avx(auVar28,ZEXT416(*(uint *)((longlong)puVar15 + 0xc)),
                                                0x30);
                        pauVar27[lVar25 + 9] = auVar28;
                        *(int *)pauVar27[8] = *(int *)pauVar27[8] + 1;
                        if (DAT_148d37840 != '\0') {
                          FUN_140295ce0(&local_418," %s: %s",&DAT_142afb490,&DAT_142afb490);
                        }
                      }
                      lVar24 = lVar24 + 1;
                    } while (lVar24 < (int)uVar16);
                  }
                }
                FUN_1428714a0(local_2f8 + 0x1b,0,0xd0);
                FUN_1428714a0(local_148 + 1,0,0xd0);
                FUN_1413520a0(pauVar27,pauVar27 + 1);
                local_2f8[0x1a] = *(undefined8 *)(*(longlong *)pauVar27[1] + 0x60);
                lVar24 = 0;
                local_148[0] = 0;
                local_2f8[0] = -0x5655028d08914a2;
                local_2f8[1] = 0xebbcf44e96df858d;
                local_2f8[2] = 0x7af828d8d9338627;
                local_2f8[3] = 0x305a43b5867f022c;
                local_2f8[4] = 0xfdd5ba7ea8c1ae43;
                local_2f8[5] = 0xf6e6d3bcfe6ffe98;
                local_2f8[6] = 0x611363e92a7d9a53;
                local_2f8[7] = 0x8423a3dd2a589fb1;
                local_2f8[8] = 0xea9d826b12c23615;
                local_2f8[9] = 0x15f86328a91e5381;
                local_2f8[10] = 0x304eefec135abe7f;
                local_2f8[0xb] = 0x82a962f6ddc395db;
                local_2f8[0xc] = 0xb99a9c61a4042e14;
                local_2f8[0xd] = 0x71fa258110722b5;
                local_2f8[0xe] = 0x6b56eea10beaf4b0;
                local_2f8[0xf] = 0x50697674ab4e02ce;
                local_2f8[0x10] = 0x5466be7d59e6529d;
                local_2f8[0x11] = 0xc0bb890d2d34e786;
                local_2f8[0x12] = 0x418a477f78b1629b;
                local_2f8[0x13] = 0xf6e93da293df05a3;
                local_2f8[0x14] = 0xa13c45a4f454948f;
                local_2f8[0x15] = 0x9ee75f0013d00ad6;
                local_2f8[0x16] = 0xb008d5d47ad3b261;
                local_2f8[0x17] = 0x9267496f299ac49;
                local_2f8[0x18] = 0x718de60f48315238;
                local_2f8[0x19] = 0xe05251992568c05c;
                if ((*(longlong *)(lVar1 + 0x18) == -0x5c32aa0ae42aed6b) ||
                   (*(longlong *)(lVar1 + 0x18) == 0x7c5a99e1c019973b)) {
                  uVar16 = 1;
                  do {
                    uVar3 = *(undefined8 *)((longlong)local_2f8 + lVar24);
                    local_430 = (undefined1  [16])0x0;
                    local_420 = 0;
                    FUN_141351c70(local_430,uVar3);
                    if (local_420 != 0) {
                      FUN_1413520a0(local_430,&local_420);
                      *(undefined8 *)((longlong)local_2f8 + lVar24 + 0xd8) =
                           *(undefined8 *)(local_420 + 0x60);
                      *(undefined8 *)((longlong)local_148 + lVar24 + 8U) = uVar3;
                    }
                    uVar16 = uVar16 + 1;
                    lVar24 = lVar24 + 8;
                  } while (uVar16 < 0x1b);
                }
                local_494 = 0;
                local_478 = 0;
                do {
                  uVar20 = 0;
                  lVar24 = *(longlong *)((longlong)local_2f8 + local_478 + 0xd0);
                  if ((lVar24 != 0) &&
                     (puVar21 = *(uint **)(lVar24 + 0x180), local_470 = puVar21,
                     puVar21 != (uint *)0x0)) {
                    local_498 = 0;
                    if (*puVar21 != 0) {
                      if (*puVar21 == 0) {
                        pcVar8 = (code *)FUN_14122f860();
                        if (pcVar8 != (code *)0x0) {
                          (*pcVar8)();
                        }
                        pcVar8 = (code *)FUN_14122f840();
                        if (pcVar8 != (code *)0x0) {
                          (*pcVar8)();
                        }
                        pcVar8 = (code *)FUN_14122f850();
                        if (pcVar8 != (code *)0x0) {
                          (*pcVar8)();
                        }
                        pcVar8 = (code *)FUN_14122f830();
                        if (pcVar8 != (code *)0x0) {
                          local_4b0 = 0;
                          local_4b8 = 0x71;
                          (*pcVar8)("index < m_numMaterials",
                                    "c:\\branches\\discbot03\\t2r-pc-1.6.0\\shared\\src\\ndlib\\render\\interface\\material-table.h"
                                    ,"MaterialTable::GetMaterial",&DAT_142af4f70);
                        }
                    /* WARNING: Subroutine does not return */
                        FUN_14122f1e0();
                      }
                      do {
                        uVar17 = 0;
                        uVar16 = (uint)uVar20;
                        lVar24 = uVar20 * 0x2c0 + *(longlong *)(puVar21 + 4);
                        if (((lVar24 != 0) &&
                            (pcVar9 = (char *)FUN_141675780(lVar24), pcVar9 != (char *)0x0)) &&
                           (*pcVar9 != '\0')) {
                          puVar11 = *(uint **)(lVar1 + 0x58);
                          if (*puVar11 != 0) {
                            do {
                              puVar21 = local_470;
                              if (7 < (uint)uVar17) break;
                              lVar10 = FUN_142873198(pcVar9,*(undefined8 *)
                                                             (*(longlong *)(puVar11 + 2) +
                                                             uVar17 * 8));
                              if (lVar10 != 0) {
                                *(undefined8 *)(pauVar27[0x12] + uVar17 * 8 + 8) =
                                     *(undefined8 *)(lVar24 + 0x228);
                              }
                              uVar22 = (uint)uVar17 + 1;
                              uVar17 = (ulonglong)uVar22;
                              puVar11 = *(uint **)(lVar1 + 0x58);
                              puVar21 = local_470;
                            } while (uVar22 < *puVar11);
                          }
                          lVar10 = local_478;
                          uVar22 = 0;
                          puVar11 = *(uint **)(lVar1 + 0x60);
                          if (*puVar11 != 0) {
                            do {
                              puVar21 = local_470;
                              uVar16 = local_498;
                              if (7 < uVar22) break;
                              lVar25 = FUN_142873198(pcVar9,*(undefined8 *)
                                                             (*(longlong *)(puVar11 + 2) +
                                                             (ulonglong)uVar22 * 8));
                              if ((lVar25 != 0) &&
                                 (*(undefined8 *)(pauVar27[0x16] + (ulonglong)uVar22 * 8 + 8) =
                                       *(undefined8 *)(lVar24 + 0x228), uVar22 == 0)) {
                                *(undefined8 *)(pauVar27[0x1a] + 8) =
                                     *(undefined8 *)((longlong)local_148 + lVar10);
                              }
                              uVar22 = uVar22 + 1;
                              puVar11 = *(uint **)(lVar1 + 0x60);
                              puVar21 = local_470;
                              uVar16 = local_498;
                            } while (uVar22 < *puVar11);
                          }
                        }
                        local_498 = uVar16 + 1;
                        uVar20 = (ulonglong)local_498;
                      } while (local_498 < *puVar21);
                    }
                  }
                  local_494 = local_494 + 1;
                  local_478 = local_478 + 8;
                } while (local_494 < 0x1b);
                uVar16 = *(uint *)(local_468 + 0x50);
                *(uint *)(local_468 + 0x50) = (uVar16 + 1 ^ uVar16) & 0x1fffffff ^ uVar16;
                param_2 = local_480;
                param_3 = local_488;
                param_1 = local_468;
                param_4 = local_460;
              }
            }
          }
          else {
            FUN_14156eee0("Bad :meshes reference in look2 \'%s\' -- double check that all references point to valid look2 meshes\n"
                          ,&DAT_142afb490);
            param_2 = local_480;
          }
        }
        else {
          FUN_141531dc0(param_1,param_2,param_3,lVar1);
          param_2 = local_480;
        }
      }
      local_490 = local_490 + 1;
    } while (local_490 < *(uint *)(param_4 + 1));
    *(int *)(param_2 + 0x18) = *(int *)(param_2 + 0x18) + -1;
  }
  return;
}

