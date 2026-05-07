# Infrastructure (Bicep)

Azure 環境をコードで管理する。

## ディレクトリ

```
infra/
├── main.bicep           # トップレベル合成
├── modules/             # リソース種別ごとのモジュール
│   ├── acr.bicep
│   ├── aca.bicep        # Container Apps 環境 + アプリ
│   ├── postgres.bicep
│   ├── storage.bicep    # Blob ライフサイクル管理含む
│   ├── servicebus.bicep
│   ├── keyvault.bicep
│   └── frontdoor.bicep  # WAF 付き
└── parameters/
    ├── dev.bicepparam
    ├── stg.bicepparam
    └── prod.bicepparam
```

## デプロイ

```bash
az deployment sub create \
    --location japaneast \
    --template-file main.bicep \
    --parameters parameters/dev.bicepparam
```
