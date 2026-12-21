# Source and license boundaries

The [MIT license](LICENSE) covers only original contributions that the contributors have rights to license. It grants no rights in vendor materials, extracted data, firmware, trademarks or third-party portions of the hardware implementation. This is an independent project.

**Annapurna Labs Ltd. © 2013.** The source headers below reference the Annapurna Labs Commercial License Agreement and restrict use to devices or systems developed by or for Annapurna Labs. Verify that you have the necessary rights before obtaining or using those materials. Public availability alone does not establish permission. No right to redistribute these tables has been established.

The [reference kernel archive](https://github.com/tusc/wireguard-kmod/blob/main/src/bases/linux-2.4.tar.gz) is from a different software build. The reviewed archive has SHA-256 `9d1a90640f3a302817466e42bf4232bc4965641db1d442438e59d5086d91349e`.

- Under `drivers/soc/alpine/HAL/drivers/serdes/`, the files `al_hal_serdes_hssp_xtra_cfg_sgmii_156.h` and `al_hal_serdes_hssp_xtra_cfg_sgmii_2_5g_156.h` define the two 93-entry profiles. The workstation tool parses only these data entries and verifies their combined digest. It never executes the archive.
- Under `drivers/net/ethernet/al/`, the register definitions and programming sequence in `al_mod_hal_serdes_hssp_regs.h`, `al_mod_hal_serdes_hssp_internal_regs.h` and `al_mod_hal_serdes_hssp_init.c` informed the helper, including the final TX driver override, common settings and reset sequence. Treat vendor-derived portions as excluded from the MIT grant.

The original public commit embedded the tables. Current source packages omit them. Old history and existing clones may still contain them. Do not redistribute old copies or add generated profiles to Git, issues, artifacts or releases. Use the synthetic simulator if you lack authorization. The repository does not include an Annapurna Labs license grant.
