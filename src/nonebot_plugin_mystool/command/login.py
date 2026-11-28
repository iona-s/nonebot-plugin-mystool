import asyncio
import json
from typing import Optional, Union

from nonebot import on_command
from nonebot.adapters.onebot.v11 import MessageEvent as OneBotV11MessageEvent, MessageSegment as OneBotV11MessageSegment
from nonebot.adapters.qq import MessageSegment as QQGuildMessageSegment, DirectMessageCreateEvent, \
    MessageEvent as QQGuildMessageEvent
from nonebot.adapters.qq.exception import AuditException
from nonebot.exception import ActionFailed
from nonebot.internal.matcher import Matcher
from nonebot.internal.params import ArgStr
from nonebot.params import T_State

from ..api.common import get_device_fp, fetch_hyp_qrcode, query_hyp_qrcode, get_bbs_stoken_by_hyp_stoken, \
    refresh_cookies_by_stoken
from ..command.common import CommandRegistry
from ..model import PluginDataManager, plugin_config, UserAccount, UserData, CommandUsage, BBSCookies, \
    QueryGameTokenQrCodeStatus, GetCookieStatus
from ..utils import logger, COMMAND_BEGIN, GeneralMessageEvent, GeneralPrivateMessageEvent, \
    GeneralGroupMessageEvent, \
    read_blacklist, read_whitelist, generate_device_id, generate_qr_img, generate_fp_locally

__all__ = ["get_cookie", "output_cookies"]

get_cookie = on_command(plugin_config.preference.command_start + '登录', priority=4, block=True)

CommandRegistry.set_usage(
    get_cookie,
    CommandUsage(
        name="登录",
        description="跟随指引，通过电话获取短信方式绑定米游社账户，配置完成后会自动开启签到、米游币任务，后续可制定米游币自动兑换计划。"
    )
)


@get_cookie.handle()
async def handle_first_receive(event: Union[GeneralMessageEvent]):
    user_num = len(set(PluginDataManager.plugin_data.users.values()))  # 由于加入了用户数据绑定功能，可能存在重复的用户数据对象，需要去重
    if plugin_config.preference.enable_blacklist:
        if event.get_user_id() in read_blacklist():
            await get_cookie.finish("⚠️您已被加入黑名单，无法使用本功能")
    elif plugin_config.preference.enable_whitelist:
        if event.get_user_id() not in read_whitelist():
            await get_cookie.finish("⚠️您不在白名单内，无法使用本功能")
    if user_num <= plugin_config.preference.max_user or plugin_config.preference.max_user in [-1, 0]:
        # 获取用户数据对象
        user_id = event.get_user_id()
        PluginDataManager.plugin_data.users.setdefault(user_id, UserData())
        user = PluginDataManager.plugin_data.users[user_id]
        # 如果是QQ频道，需要记录频道ID
        if isinstance(event, DirectMessageCreateEvent):
            user.qq_guild[user_id] = event.channel_id

        # 1. 获取米游社扫码登录二维码（HYP 启动器扫码；旧的 hk4e-sdk GameToken 扫码已无法完成确认）
        login_status, fetch_qrcode_ret = await fetch_hyp_qrcode()
        if fetch_qrcode_ret:
            qrcode_url, qrcode_ticket, qrcode_device_id = fetch_qrcode_ret
            await get_cookie.send("请用米游社App扫描下面的二维码进行登录")
            image_bytes = generate_qr_img(qrcode_url)
            if isinstance(event, OneBotV11MessageEvent):
                msg_img = OneBotV11MessageSegment.image(image_bytes)
            elif isinstance(event, QQGuildMessageEvent):
                msg_img = QQGuildMessageSegment.file_image(image_bytes)
            else:
                await get_cookie.finish("⚠️发送二维码失败，无法登录")
            try:
                await get_cookie.send(msg_img)
            except (ActionFailed, AuditException) as e:
                if isinstance(e, ActionFailed):
                    logger.exception("发送包含二维码的登录消息失败")
                    await get_cookie.finish("⚠️发送二维码失败，无法登录")

            # 2. 等待扫码确认，得到启动器作用域的 stoken_v2 和 mid
            qrcode_query_times = round(
                plugin_config.preference.qrcode_wait_time / plugin_config.preference.qrcode_query_interval
            )
            qr_cookies: Optional[BBSCookies] = None
            for _ in range(qrcode_query_times):
                login_status, qr_cookies = await query_hyp_qrcode(qrcode_ticket, qrcode_device_id)
                if qr_cookies:
                    break
                elif login_status.qrcode_init or login_status.qrcode_scanned:
                    await asyncio.sleep(plugin_config.preference.qrcode_query_interval)
                    continue
                elif login_status.qrcode_expired:
                    await get_cookie.finish("⚠️二维码已过期，登录失败")
                else:
                    break
            else:
                await get_cookie.finish("⚠️获取二维码扫描状态超时，请尝试重新登录")

            if qr_cookies:
                bbs_uid = qr_cookies.bbs_uid
                logger.success(f"用户 {bbs_uid} 扫码登录已确认")
                account = PluginDataManager.plugin_data.users[user_id].accounts.get(bbs_uid)
                """当前的账户数据对象"""
                if not account or not account.cookies:
                    cookies = BBSCookies()
                    cookies.bbs_uid = bbs_uid
                    user.accounts.update({
                        bbs_uid: UserAccount(
                            phone_number=None,
                            cookies=cookies,
                            device_id_ios=generate_device_id(),
                            device_id_android=generate_device_id())
                    })
                    account = user.accounts[bbs_uid]
                fp_status, device_fp = await get_device_fp(account.device_id_ios)
                if fp_status:
                    account.device_fp = device_fp
                    logger.success(f"用户 {bbs_uid} 成功获取 device_fp")

                # 3. 启动器作用域的 stoken 换成米游社 App 作用域（米游币任务需要）
                login_status, bbs_cookies = await get_bbs_stoken_by_hyp_stoken(
                    qr_cookies,
                    qrcode_device_id,
                    account.device_fp or generate_fp_locally()
                )
                if login_status:
                    logger.success(f"用户 {bbs_uid} 成功换取米游社 App stoken")
                else:
                    logger.warning(f"用户 {bbs_uid} 换取米游社 App stoken 失败，改用扫码得到的 stoken，米游币任务可能失败")
                    bbs_cookies = qr_cookies
                # 新登录的 stoken_v2 优先；清掉旧的 stoken_v1，否则 stoken 属性仍会返回旧值
                account.cookies.stoken_v1 = None
                account.cookies.update(bbs_cookies)
                PluginDataManager.write_plugin_data()

                # 4. 用 stoken_v2 + mid 换取 cookie_token / ltoken（同时保存插件数据）
                login_status = await refresh_cookies_by_stoken(account, force=True)
                if login_status:
                    logger.success(f"{plugin_config.preference.log_head}米游社账户 {bbs_uid} 绑定成功")
                    await get_cookie.finish(f"🎉米游社账户 {bbs_uid} 绑定成功")

        if not login_status:
            notice_text = "⚠️登录失败："
            if isinstance(login_status, QueryGameTokenQrCodeStatus):
                if login_status.qrcode_expired:
                    notice_text += "登录二维码已过期！"
            if isinstance(login_status, GetCookieStatus):
                if login_status.missing_bbs_uid:
                    notice_text += "Cookies缺少 bbs_uid（例如 ltuid, stuid）"
                elif login_status.missing_login_ticket:
                    notice_text += "Cookies缺少 login_ticket！"
                elif login_status.missing_cookie_token:
                    notice_text += "Cookies缺少 cookie_token！"
                elif login_status.missing_stoken:
                    notice_text += "Cookies缺少 stoken！"
                elif login_status.missing_stoken_v1:
                    notice_text += "Cookies缺少 stoken_v1"
                elif login_status.missing_stoken_v2:
                    notice_text += "Cookies缺少 stoken_v2"
                elif login_status.missing_mid:
                    notice_text += "Cookies缺少 mid"
            if login_status.login_expired:
                notice_text += "登录失效！"
            elif login_status.incorrect_return:
                notice_text += "服务器返回错误！"
            elif login_status.network_error:
                notice_text += "网络连接失败！"
            else:
                notice_text += "未知错误！"
            notice_text += " 如果部分步骤成功，你仍然可以尝试获取收货地址、兑换等功能"
            await get_cookie.finish(notice_text)

    else:
        await get_cookie.finish('⚠️目前可支持使用用户数已经满啦~')


output_cookies = on_command(
    plugin_config.preference.command_start + '导出Cookies',
    aliases={plugin_config.preference.command_start + '导出Cookie', plugin_config.preference.command_start + '导出账号',
             plugin_config.preference.command_start + '导出cookie',
             plugin_config.preference.command_start + '导出cookies'}, priority=4,
    block=True)

CommandRegistry.set_usage(
    output_cookies,
    CommandUsage(
        name="导出Cookies",
        description="导出绑定的米游社账号的Cookies数据"
    )
)


@output_cookies.handle()
async def handle_first_receive(event: Union[GeneralMessageEvent], state: T_State):
    """
    Cookies导出命令触发
    """
    if isinstance(event, GeneralGroupMessageEvent):
        await output_cookies.finish("⚠️为了保护您的隐私，请私聊进行Cookies导出。")
    user_account = PluginDataManager.plugin_data.users[event.get_user_id()].accounts
    if not user_account:
        await output_cookies.finish(f"⚠️你尚未绑定米游社账户，请先使用『{COMMAND_BEGIN}登录』进行登录")
    elif len(user_account) == 1:
        account = next(iter(user_account.values()))
        state["bbs_uid"] = account.bbs_uid
    else:
        msg = "您有多个账号，您要导出哪个账号的Cookies数据？\n"
        msg += "\n".join(map(lambda x: f"🆔{x}", user_account))
        msg += "\n🚪发送“退出”即可退出"
        await output_cookies.send(msg)


@output_cookies.got('bbs_uid')
async def _(event: Union[GeneralPrivateMessageEvent], matcher: Matcher, bbs_uid=ArgStr()):
    """
    根据手机号设置导出相应的账户的Cookies
    """
    if bbs_uid == '退出':
        await matcher.finish('🚪已成功退出')
    user_account = PluginDataManager.plugin_data.users[event.get_user_id()].accounts
    if bbs_uid in user_account:
        await output_cookies.finish(json.dumps(user_account[bbs_uid].cookies.to_dict(cookie_type=True), indent=4))
    else:
        await matcher.reject('⚠️您输入的账号不在以上账号内，请重新输入')
