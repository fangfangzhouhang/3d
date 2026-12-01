# MicroCleaningVision 固件

[STM32F103C8T6](STM32F103C8T6/README.md) 是现行主机程序所用的原平台。联合固件把泵、运动和安全逻辑编进同一工程，另保留 Stage 1 兼容工程。

[STM32F407ZGT6](STM32F407ZGT6/README.md) 是新平台的软件候选版 **MCV-F407 v1.0.0-rc2**。本目录收录可构建源码与离线验证记录，RC2 尚待开发板和负载验收。生产泵阀仍禁用。

~~~text
firmware/
├── README.md
├── DEVELOPMENT_HISTORY.md
├── STM32F103C8T6/
│   ├── README.md
│   ├── common/       联合入口、板级、安全、协议、Keil、旧工程和测试
│   ├── motion/
│   └── pump/
├── STM32F407ZGT6/
│   ├── README.md
│   ├── MicroCleaningVision_F407_Stage332A.ioc
│   ├── Core/  Drivers/  USER/  MDK-ARM/  Docs/  Tests/
├── protocol/
│   ├── README.md
│   └── F407/Host_Integration_Contract_v1.0.0-rc2.md
├── commissioning/Gate0-8_实物联调进度记录.md
└── system_config/calibration/
    ├── gate5_scope_nozzle_offset.json
    ├── mm_per_px.json
    └── path_placeholders.json
~~~

上位机接入 F407 以 [RC2 Host Contract](protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md) 为唯一协议依据。F103 文档及新旧差异从 [协议索引](protocol/README.md) 进入。标定 JSON 只移动了位置，数值、证据状态和内容哈希保持。

[固件发展历史](DEVELOPMENT_HISTORY.md) · [实物联调历史](commissioning/Gate0-8_实物联调进度记录.md) · [目录迁移与验证](STM32F407ZGT6/Docs/Repository_Reorganization_Report.md)
