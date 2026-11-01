
/* WARNING: Function: __security_check_cookie replaced with injection: security_check_cookie */
/* WARNING: Globals starting with '_' overlap smaller symbols at the same address */

void FUN_1415312a0(longlong *param_1,longlong param_2,int param_3,longlong param_4,longlong *param_5
                  ,longlong param_6,longlong *param_7,int *param_8,longlong *param_9)

{
  longlong *plVar1;
  longlong lVar2;
  undefined8 *puVar3;
  undefined1 uVar4;
  int iVar5;
  longlong lVar6;
  undefined8 *puVar7;
  longlong *plVar8;
  uint uVar9;
  uint uVar10;
  longlong *plVar11;
  byte bVar13;
  longlong *plVar14;
  longlong *plVar15;
  float fVar16;
  undefined8 uVar17;
  undefined8 uVar18;
  float fVar19;
  float fVar20;
  undefined1 auStack_d38 [32];
  longlong *local_d18;
  longlong *local_d08;
  longlong *local_d00;
  undefined8 local_cf8;
  undefined1 *local_cf0;
  longlong local_ce8;
  undefined4 local_ce0;
  longlong *local_cd8;
  undefined4 local_cd0;
  undefined1 local_cc8 [16];
  longlong local_cb8;
  undefined4 local_cb0;
  longlong *local_ca8;
  uint local_ca0;
  undefined1 local_c98 [32];
  uint local_c78 [2];
  longlong local_c70 [128];
  undefined8 local_870;
  undefined8 local_868;
  ulonglong local_68;
  longlong *plVar12;
  
  local_68 = DAT_143889238 ^ (ulonglong)auStack_d38;
  plVar11 = (longlong *)0x0;
  local_d08 = param_5;
  param_5 = (longlong *)*param_5;
  local_d00 = param_7;
  if ((param_5 == (longlong *)0x0) || (param_5[-1] != -0x40db1e4945216234)) {
    param_5 = plVar11;
  }
  if (param_2 == 0) {
    param_2 = 0x2eb0d48564280b68;
  }
  FUN_14124c120(local_c98);
  FUN_14124d3a0(local_c98,(int)param_2 + param_3);
  local_d18 = param_1 + 0x1131;
  if (param_9 == (longlong *)0x0) {
    lVar2 = local_d08[2];
    lVar6 = local_d08[3];
  }
  else {
    lVar2 = *param_9;
    lVar6 = param_9[1];
  }
  *local_d18 = lVar2;
  param_1[0x1132] = lVar6;
  if (param_5 == (longlong *)0x0) {
    *(undefined1 *)((longlong)param_1 + 0x84) = 0;
    *param_1 = param_4;
    plVar1 = plVar11;
    if (param_4 != 0) {
      puVar3 = (undefined8 *)FUN_14124a9a0(&local_d08,param_4,"-ambient-occluders*",1);
      plVar1 = (longlong *)*puVar3;
    }
    param_1[5] = (longlong)plVar1;
    local_cb8 = 0;
    local_cc8 = (undefined1  [16])0x0;
    FUN_141351c70(local_cc8,param_4);
    FUN_1413520a0(local_cc8,&local_cb8);
    if (local_cb8 == 0) {
      if ((*(uint *)(param_1 + 10) & 0x1fffffff) + *(int *)((longlong)param_1 + 0x54) < 0x40) {
        iVar5 = *(int *)((longlong)param_1 + 0x54) + 1;
        *(int *)((longlong)param_1 + 0x54) = iVar5;
        param_1[(ulonglong)(0x40 - iVar5) * 0x44 + 0x48] = param_4;
      }
    }
    else {
      *(uint *)(param_1 + 10) = *(uint *)(param_1 + 10) & 0xe0000001 | 1;
      param_1[0x48] = param_4;
      param_1[0x12] = local_cc8._0_8_;
      param_1[0x13] = local_cc8._8_8_;
      param_1[0x14] = local_cb8;
      if (param_8 != (int *)0x0) {
        local_c78[1] = 0xffffffff;
        puVar3 = &local_868;
        lVar2 = 0x80;
        do {
          puVar3[-1] = 0;
          *(undefined4 *)puVar3 = 0;
          *(undefined4 *)((longlong)puVar3 + 4) = 0x3f800000;
          puVar3 = puVar3 + 2;
          lVar2 = lVar2 + -1;
        } while (lVar2 != 0);
        FUN_1428714a0(local_c70,0,0x400);
        local_c78[0] = 0;
        uVar9 = 0;
        if ((*local_d00 != 0) && (uVar9 = 0, *(longlong *)(*local_d00 + -8) == -0x40db1e4945216234))
        {
          local_cf0 = local_c98;
          local_cf8 = 0;
          local_cd8 = param_1 + 0x1133;
          local_d18 = param_1 + 0x1131;
          local_ce0 = 0;
          local_cd0 = 0;
          local_ce8 = param_2;
          FUN_141532be0(param_1,&local_cf8,local_c78);
          uVar9 = local_c78[0];
        }
        bVar13 = 1;
        plVar1 = plVar11;
        plVar14 = plVar11;
        plVar15 = plVar11;
        if (0 < *param_8) {
          do {
            lVar2 = *(longlong *)((longlong)plVar1 + *(longlong *)(param_8 + 2));
            plVar8 = plVar11;
            plVar12 = plVar11;
            uVar10 = 0;
            if (0 < (int)uVar9) {
              do {
                uVar10 = (uint)plVar12;
                if (local_c70[(longlong)plVar8] == lVar2) break;
                uVar10 = uVar10 + 1;
                plVar12 = (longlong *)(ulonglong)uVar10;
                plVar8 = (longlong *)((longlong)plVar8 + 1);
              } while ((int)uVar10 < (int)uVar9);
            }
            *(byte *)((longlong)param_1 + 0xab) = *(byte *)((longlong)param_1 + 0xab) | bVar13;
            uVar17 = _DAT_142af96e0;
            uVar18 = _UNK_142af96e8;
            if ((int)uVar10 < (int)uVar9) {
              uVar17 = (&local_870)[(longlong)plVar8 * 2];
              uVar18 = (&local_868)[(longlong)plVar8 * 2];
            }
            puVar3 = (undefined8 *)((longlong)param_1 + 0xac + (longlong)plVar14);
            *puVar3 = uVar17;
            puVar3[1] = uVar18;
            *(longlong *)((longlong)(param_1 + 0x1e) + (longlong)plVar1) = lVar2;
            uVar10 = (int)plVar15 + 1;
            bVar13 = bVar13 * '\x02';
            plVar1 = plVar1 + 1;
            plVar14 = plVar14 + 2;
            plVar15 = (longlong *)(ulonglong)uVar10;
          } while ((int)uVar10 < *param_8);
        }
      }
    }
  }
  else {
    *(undefined1 *)((longlong)param_1 + 0x84) = 1;
    lVar2 = *param_5;
    if (param_6 != 0) {
      lVar2 = param_4;
    }
    *param_1 = lVar2;
    plVar1 = (longlong *)*local_d00;
    if ((plVar1 == (longlong *)0x0) || (plVar1[-1] != -0x40db1e4945216234)) {
      plVar1 = &DAT_142e3f438;
    }
    param_1[1] = *plVar1;
    param_1[5] = param_5[0x22];
    *(byte *)((longlong)param_1 + 0x82) = *(byte *)(param_5 + 0x23) & 1;
    *(byte *)((longlong)param_1 + 0x83) = *(byte *)(param_5 + 0x23) >> 1 & 1;
    param_1[7] = param_5[0x2b];
    *(char *)((longlong)param_1 + 0x81) = (char)param_5[0x2d];
    *(uint *)(param_1 + 10) =
         *(uint *)(param_1 + 10) ^
         ((uint)*(byte *)(param_5 + 0x23) << 0x1b ^ *(uint *)(param_1 + 10)) & 0x20000000;
    uVar9 = ((uint)*(byte *)(param_5 + 0x23) << 0x1b ^ *(uint *)(param_1 + 10)) & 0x40000000 ^
            *(uint *)(param_1 + 10);
    *(uint *)(param_1 + 10) = uVar9;
    *(uint *)(param_1 + 10) =
         ((uint)*(byte *)(param_5 + 0x23) << 0x1b ^ uVar9) & 0x7fffffff ^
         (uint)*(byte *)(param_5 + 0x23) << 0x1b;
    lVar6 = 0x80;
    *(int *)((longlong)param_1 + 0x5c) = (int)param_5[0x35];
    *(undefined4 *)(param_1 + 0xc) = *(undefined4 *)((longlong)param_5 + 0x1ac);
    *(int *)((longlong)param_1 + 100) = (int)param_5[0x36];
    *(undefined4 *)(param_1 + 0xd) = *(undefined4 *)((longlong)param_5 + 0x1b4);
    lVar2 = ((longlong *)param_5[0x37])[1];
    param_1[0xe] = *(longlong *)param_5[0x37];
    param_1[0xf] = lVar2;
    *(undefined1 *)(param_1 + 0x10) = *(undefined1 *)((longlong)param_5 + 0x119);
    local_ca8 = param_1 + 0x1133;
    puVar3 = &local_868;
    local_cc8._8_8_ = local_c98;
    local_cc8._0_8_ = param_5;
    local_cb0 = 0;
    local_ca0 = 0;
    local_c78[1] = 0xffffffff;
    do {
      puVar3[-1] = 0;
      *(undefined4 *)puVar3 = 0;
      *(undefined4 *)((longlong)puVar3 + 4) = 0x3f800000;
      puVar3 = puVar3 + 2;
      lVar6 = lVar6 + -1;
    } while (lVar6 != 0);
    local_cb8 = param_2;
    FUN_1428714a0(local_c70,0,0x400);
    local_c78[0] = 0;
    FUN_141532be0(param_1,local_cc8,local_c78,param_5);
    if ((int)param_5[0x15] != 0) {
      FUN_141531dc0(param_1,local_cc8,local_c78,param_5 + 0x14);
    }
    if ((int)param_5[0x17] != 0) {
      FUN_1415328e0(param_1,local_cc8,param_5 + 0x16);
    }
    if (param_6 != 0) {
      if (*(int *)(param_6 + 0x18) != 0) {
        FUN_141531dc0(param_1,local_cc8,local_c78,param_6 + 0x10);
      }
      if (*(int *)(param_6 + 0x28) != 0) {
        FUN_1415328e0(param_1,local_cc8,param_6 + 0x20);
      }
    }
    lVar2 = param_5[0x20];
    puVar3 = (undefined8 *)param_5[0x21];
    if (0 < (int)lVar2) {
      puVar7 = puVar3;
      plVar1 = plVar11;
      do {
        if ((longlong)(int)lVar2 <= (longlong)plVar11) break;
        uVar9 = (int)plVar1 + 1;
        plVar1 = (longlong *)(ulonglong)uVar9;
        *(undefined8 *)((longlong)param_1 + (0x8940 - (longlong)puVar3) + (longlong)puVar7) =
             *puVar7;
        plVar11 = (longlong *)((longlong)plVar11 + 1);
        puVar7 = puVar7 + 1;
      } while (uVar9 < 8);
    }
    *(undefined1 *)((ulonglong)local_ca0 + 0x8998 + (longlong)param_1) = 0;
    fVar19 = *(float *)(param_5 + 0x2c);
    fVar20 = *(float *)((longlong)param_5 + 0x164);
    if ((local_d08[1] != 0) &&
       (lVar2 = FUN_1413578a0(local_d08[1],0xbf24e1b6bade9dcc,0), lVar2 != 0)) {
      if ((*(int *)(lVar2 + 0x40) == 0) || (*(int *)(lVar2 + 0x40) != 1)) {
        fVar19 = *(float *)(lVar2 + 0x38);
        fVar20 = *(float *)(lVar2 + 0x3c);
      }
      else {
        fVar19 = fVar19 * *(float *)(lVar2 + 0x38);
        fVar20 = fVar20 * *(float *)(lVar2 + 0x3c);
      }
      if ((*(char *)((longlong)param_1 + 0x82) == '\0') && ((*(byte *)(lVar2 + 0x44) & 1) == 0)) {
        uVar4 = 0;
      }
      else {
        uVar4 = 1;
      }
      *(undefined1 *)((longlong)param_1 + 0x82) = uVar4;
      if ((*(char *)((longlong)param_1 + 0x83) == '\0') && ((*(byte *)(lVar2 + 0x44) & 2) == 0)) {
        uVar4 = 0;
      }
      else {
        uVar4 = 1;
      }
      *(undefined1 *)((longlong)param_1 + 0x83) = uVar4;
    }
    if ((fVar19 != DAT_142af88e0) || (fVar20 != DAT_142af88e0)) {
      fVar16 = (float)FUN_14124d2a0(local_c98);
      *(float *)(param_1 + 0xb) = fVar16 * (fVar20 - fVar19) + fVar19;
    }
  }
  return;
}

