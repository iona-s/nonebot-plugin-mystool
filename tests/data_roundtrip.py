"""插件数据/配置文件往返测试：读入 -> 模型 -> 写出，检查数据是否保持不变。

用于验证 Pydantic v1 / v2 兼容改动不会破坏已有的用户数据。只导入 model 包，不加载整个插件。

用法（在任意目录下，会把数据复制到临时目录再测试，不修改原文件）:
    python tests/data_roundtrip.py <插件数据目录> <输出 JSON 路径> [对照 JSON 路径]

插件数据目录即 NoneBot 项目下的 data/nonebot-plugin-mystool，需包含 dataV2.json 和 configV2.json。
给出对照 JSON（另一个 Pydantic 版本的输出）时，会额外比较两次输出是否一致。
"""

import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def diff(a, b, path="$"):
    """返回两个 JSON 对象之间所有不同之处的路径"""
    if type(a) is not type(b):
        return [f"{path}: {a!r} != {b!r}"]
    if isinstance(a, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: {'缺失' if k not in b else '多出'}")
            else:
                out += diff(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path}: 长度 {len(a)} != {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


def normalize(data: dict) -> dict:
    """消除与语义无关的差异：v1 旧版写出的冗余 stoken 键、兑换计划集合的顺序"""
    data = json.loads(json.dumps(data))
    for user in data.get("users", {}).values():
        for account in user.get("accounts", {}).values():
            account.get("cookies", {}).pop("stoken", None)
        plans = user.get("exchange_plans", [])
        for plan in plans:
            plan.get("account", {}).get("cookies", {}).pop("stoken", None)
        plans.sort(key=lambda p: json.dumps(p, sort_keys=True))
    return data


def main() -> int:
    src_data_dir, out_path = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    other = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None

    work = Path(tempfile.mkdtemp())
    shutil.copytree(src_data_dir, work / "data" / "nonebot-plugin-mystool")
    os.chdir(work)

    import nonebot
    import pydantic

    nonebot.init(driver="~none")
    pkg = types.ModuleType("nonebot_plugin_mystool")
    pkg.__path__ = [str(SRC / "nonebot_plugin_mystool")]
    sys.modules["nonebot_plugin_mystool"] = pkg

    from nonebot.compat import model_dump
    from nonebot_plugin_mystool.model import (BBSCookies, PluginDataManager, plugin_config, plugin_env,
                                              model_dump_json)

    print(f"pydantic {pydantic.VERSION}")
    failures = 0

    original = json.loads((src_data_dir / "dataV2.json").read_text(encoding="utf-8"))
    dumped = json.loads(model_dump_json(PluginDataManager.plugin_data))
    d = diff(normalize(original), normalize(dumped))
    print(f"[dataV2.json] 用户 {len(dumped['users'])}，往返差异 {len(d)} 处")
    for line in d[:30]:
        print("   ", line)
    failures += bool(d)

    original_cfg = json.loads((src_data_dir / "configV2.json").read_text(encoding="utf-8"))
    dumped_cfg = json.loads(model_dump_json(plugin_config))
    d = diff(original_cfg, dumped_cfg)
    print(f"[configV2.json] 往返差异 {len(d)} 处")
    for line in d[:30]:
        print("   ", line)

    print(f"[plugin_env] salt/device 字段数 {len(model_dump(plugin_env.salt_config))}/"
          f"{len(model_dump(plugin_env.device_config))}")

    # BBSCookies 行为（原 docstring 中的用例）
    c = BBSCookies(stoken="v2_abcd1234==")
    assert c.stoken_v2 and not c.stoken_v1 and c.stoken == "v2_abcd1234=="
    c = BBSCookies(stoken="abcd1234")
    c.stoken = "v2_abcd1234=="
    assert c.stoken_v1 == "abcd1234" and c.stoken_v2 == "v2_abcd1234=="
    c.bbs_uid = "123"
    assert c.stuid == c.ltuid == c.account_id == c.login_uid == "123"
    assert c.to_dict(v2_stoken=True)["stoken"] == "v2_abcd1234=="
    ct = c.to_dict(cookie_type=True)
    assert "stoken_v1" not in ct and "stoken_v2" not in ct and all(ct.values())
    assert c.update({"stuid": "456", "stoken": "xyz"}) is c and c.stuid == "456" and c.stoken_v1 == "xyz"
    assert c.update(BBSCookies(stuid="789")) is c and c.stuid == "789"
    print("[BBSCookies] 行为检查通过")

    for user in PluginDataManager.plugin_data.users.values():
        for account in user.accounts.values():
            cd = account.cookies.to_dict(v2_stoken=True, cookie_type=True)
            assert cd.get("stoken") and account.bbs_uid, account.bbs_uid
    print("[真实账号] 所有账号都能生成带 stoken 的 Cookie 字典")

    out_path.write_text(json.dumps(normalize(dumped), ensure_ascii=False, indent=2), encoding="utf-8")
    if other and other.exists():
        d = diff(json.loads(other.read_text(encoding="utf-8")), normalize(dumped))
        print(f"[跨版本] 与 {other.name} 的差异 {len(d)} 处")
        for line in d[:30]:
            print("   ", line)
        failures += bool(d)

    shutil.rmtree(work, ignore_errors=True)
    print("结果:", "通过" if not failures else "失败")
    return failures


if __name__ == "__main__":
    sys.exit(main())
