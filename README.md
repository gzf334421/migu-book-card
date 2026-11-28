# migu-book-card

咪咕书香（`com.migu.book.zhongxin` 7.71.0）兑书卡命令行工具：短信验证码登录、查卡、批量续期。

纯 Python 标准库实现，零第三方依赖（AES/GCM/RSA 全部内置），Python 3.8+ 可直接运行。

## 功能

- **验证码登录**：passport 短信登录 → 换 App 会话（`loginNew`），产出 `session.json`
- **查卡**：列出兑书卡、生效日、到期时间、剩余天数、卡点，并标注是否可延期
- **续期**：调用 `updateCardTime` 把卡有效期向后延一个月，支持单卡或全部可延期卡
- **会话复用**：`session.json` 自动落盘，之后所有命令免验证码
- **离线自检**：`keytest` 用 FIPS-197 / NIST GCM 标准向量校验内置密码学实现
- **设备取态（可选）**：已 root 设备上直接读 App 加密的登录态，短信被限频时的备用通道

## 快速开始

```bash
git clone <this-repo>
cd migu-book-card

# 1) 登录（两步）
python migu_book.py login 138xxxxxxxx          # 发码
python migu_book.py login 138xxxxxxxx 123456   # 提交 → 保存 session.json

# 2) 用
python migu_book.py cards                      # 看卡
python migu_book.py renew                      # 给所有可延期的卡续期
python migu_book.py renew --card <exchangeCardId>
```

开箱即用：7.71.0 的 5 个 **App 级常量密钥**（`req_public` / `resp_private` / `local_token_key` /
`encrypt_key` / `app_client`）已内置在 `migu_book.py` 的 `DEFAULT_KEYS` 里。它们来自 APK 的
`FormalEnvProperties` 与 `assets/misc`，全用户通用，不含任何账号信息。

想换密钥（例如官方发新版）时，把 `app_keys.example.json` 复制成 `app_keys.json` 并填对应字段，
启动时会自动覆盖内置值并打印覆盖了几个字段。

## 命令

| 命令 | 说明 |
|---|---|
| `login <手机号> [验证码]` | 不带码=发短信；带码=提交并完成登录 |
| `token <passport票据>` | 已有票据时直接换会话 |
| `status` | 会话是否被服务端认可 |
| `cards` | 兑书卡列表（含可延期标记） |
| `renew [--card ID] [--delay "YYYY-MM-DD HH:MM:SS"]` | 续期，默认只动 `delayButtonType=="1"` 的卡 |
| `expire` / `balance` | 未使用与即将过期数量 / 卡点 |
| `raw <path> '<json>' [--enc]` | 直接打任意 cportal 接口，便于二次开发 |
| `pull [adb路径]` | 从已 root 设备读登录态，免短信 |
| `keytest` | 离线密码学自检 |
| `--version` | 版本号 |

## 鉴权链（全部由 7.71.0 脱壳代码还原）

```
① passport.migu.cn 短信登录 → passport 票据
② POST /migu-cportal/book/pcenter/loginNew (XML, 无 cltk)
   → userId / msisdn / cltk / random / timestamp / oriToken / Identityid / passid
③ localToken = AES-256-GCM(oriToken, key=local_token_key, iv=03ae11a7b62b)
④ 每个请求：
   serverTms = timestamp + 本机流逝毫秒
   cltk      = AES-256-GCM(localToken, key=(serverTms + random + userId)[:32])
   头：cltk / x-timestamp / x-random / x-user-id
⑤ 报文信封：
   请求 {"aesKey": RSA1024(req_public, 随机16位), "encrypt": AES-128-ECB(随机16位, json)}
   响应 data.encrypt 用 resp_private 解出 aesKey，再 AES-128-ECB 解
⑥ 续期：POST /v1/cportal/book/bookbuy/updateCardTime
   {"exchangeCardId": 卡ID, "delayTime": 服务端给的目标到期时间}
   可延期判定：delayButtonType=="1" && isDelay!="1" && isVisible=="1"
```

业务域名：`https://cmigucitic.cmread.com:8511`，接口前缀 `/v1/cportal`、`/migu-cportal`。

## 踩过的坑

| 现象 | 真因 |
|---|---|
| 登录一直 `4005 验证码错误或已失效` | passport 的 RSA 密文要传**小写十六进制**，不是 Base64；`msisdn` 与 `dynamicPassword` 都一样 |
| 发码 `4007 手机号错误` | 同上，手机号用 Base64 密文会判错 |
| 重放抓包 headers → `517001 令牌有效期超过限制时间` | cltk 与 `x-timestamp` 成对绑定且有时效，必须按会话现算 |
| 只改 `x-timestamp` → `token解密失败` | 服务端用 `x-timestamp + x-random + x-user-id` 派生密钥解 cltk |
| 用 H5 的私钥解 App 信封失败 | H5 与 App 不是同一对 1024 位密钥 |
| jadx 打开 APK 搜不到东西 | 7.71.0 是爱加密（ijiami）加固，`classes.dex` 只有壳，真实代码在 `assets/ijiami.dat` 与 so 里，需真机内存脱壳 |

## 错误码

| 返回 | 含义 | 处理 |
|---|---|---|
| `517001 token为空` | 没带 cltk | 先 `login` / `pull` 建会话 |
| `517001 token解密失败` | cltk 与三个头不匹配，或 localToken 错 | 三者必须同源 |
| `517001 令牌有效期超过限制时间` | `x-timestamp` 与服务器偏差过大 | 重新登录；`pull` 会自动校准 |
| `23013022` | passport 票据已消费 | 票据一次性，签发后立即换 |
| `4005` | 验证码错误 / 已用 / 加密格式不对 | 手机号与验证码都传 RSA **hex**；一码一次 |
| `4007` | 手机号加密格式不对 | 同上 |
| `4010` | 发码过于频繁 | 等冷却，或改用 `pull` |
| `延期操作频繁，可在到期前发起延期` | 单卡延期频率限制 | 等窗口或换卡 |

## 说明

- 仅供学习与自用，请遵守咪咕用户协议与当地法律；因使用本工具造成的账号风险由使用者自行承担。
- 密钥是 App 内置常量，与个人账号无关；真正属于你的是 `session.json` / `pp_cookie.txt`，**不要外传**，已在 `.gitignore` 中排除。
- 续期是真实业务操作，会修改账号状态；脚本默认只处理明确标记为可延期的卡。
