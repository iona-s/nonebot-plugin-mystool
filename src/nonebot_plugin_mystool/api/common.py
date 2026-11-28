import json
import time
import uuid
from functools import partial
from typing import List, Optional, Tuple, Dict, Any, Union, Type
from urllib.parse import urlencode, urlparse, parse_qs

import httpx
import tenacity
from nonebot.compat import type_validate_python, model_dump
from pydantic import ValidationError
from requests.utils import dict_from_cookiejar

from ..model import GameRecord, GameInfo, Good, Address, BaseApiStatus, MmtData, GeetestResult, \
    GetCookieStatus, \
    CreateMobileCaptchaStatus, GetGoodDetailStatus, ExchangeStatus, GeetestResultV4, GenshinNote, GenshinNoteStatus, \
    GetFpStatus, StarRailNoteStatus, StarRailNote, UserAccount, BBSCookies, ExchangePlan, ExchangeResult, plugin_env, \
    plugin_config, QueryGameTokenQrCodeStatus, MystoolModel, PluginDataManager
from ..utils import generate_device_id, logger, generate_ds, json_body, \
    get_async_retry, generate_seed_id, generate_fp_locally, generate_passport_ds

URL_LOGIN_TICKET_BY_CAPTCHA = "https://webapi.account.mihoyo.com/Api/login_by_mobilecaptcha"
URL_LOGIN_TICKET_BY_PASSWORD = "https://webapi.account.mihoyo.com/Api/login_by_password"
URL_MULTI_TOKEN_BY_LOGIN_TICKET = ("https://api-takumi.mihoyo.com/auth/api/getMultiTokenByLoginTicket?login_ticket={0}"
                                   "&token_types=3&uid={1}")
URL_COOKIE_TOKEN_BY_CAPTCHA = "https://api-takumi.mihoyo.com/account/auth/api/webLoginByMobile"
URL_COOKIE_TOKEN_BY_STOKEN = "https://passport-api.mihoyo.com/account/auth/api/getCookieAccountInfoBySToken"
URL_LTOKEN_BY_STOKEN = "https://passport-api.mihoyo.com/account/auth/api/getLTokenBySToken"
URL_STOKEN_V2_BY_V1 = "https://passport-api.mihoyo.com/account/ma-cn-session/app/getTokenBySToken"
URL_ACTION_TICKET = ("https://api-takumi.mihoyo.com/auth/api/getActionTicketBySToken?action_type=game_role"
                     "&stoken={stoken}&uid={bbs_uid}")
URL_GAME_RECORD = "https://api-takumi-record.mihoyo.com/game_record/card/wapi/getGameRecordCard?uid={}"
URL_GAME_LIST = "https://bbs-api.mihoyo.com/apihub/api/getGameList"
URL_MYB = "https://api-takumi.mihoyo.com/common/homutreasure/v1/web/user/point?app_id=1&point_sn=myb"
URL_DEVICE_LOGIN = "https://bbs-api.mihoyo.com/apihub/api/deviceLogin"
URL_DEVICE_SAVE = "https://bbs-api.mihoyo.com/apihub/api/saveDevice"
URL_GOOD_LIST = "https://api-takumi.mihoyo.com/mall/v1/web/goods/list?app_id=1&point_sn=myb&page_size=20&page={" \
                "page}&game={game} "
URL_CHECK_GOOD = "https://api-takumi.mihoyo.com/mall/v1/web/goods/detail?app_id=1&point_sn=myb&goods_id={}"
URL_EXCHANGE = "https://api-takumi.miyoushe.com/mall/v1/web/goods/exchange"
URL_ADDRESS = "https://api-takumi.mihoyo.com/account/address/list?t={}"
URL_REGISTRABLE = "https://webapi.account.mihoyo.com/Api/is_mobile_registrable?mobile={mobile}&t={t}"
URL_CREATE_MMT = ("https://webapi.account.mihoyo.com/Api/create_mmt?scene_type=1&now={now}"
                  "&reason=user.mihoyo.com%2523%252Flogin%252Fcaptcha&action_type=login_by_mobile_captcha&t={t}")
URL_CREATE_MOBILE_CAPTCHA = "https://webapi.account.mihoyo.com/Api/create_mobile_captcha"
URL_GET_USER_INFO = "https://bbs-api.miyoushe.com/user/api/getUserFullInfo?uid={uid}"
URL_GET_DEVICE_FP = "https://public-data-api.mihoyo.com/device-fp/api/getFp"
URL_GENSHEN_NOTE_BBS = "https://api-takumi-record.mihoyo.com/game_record/app/genshin/api/dailyNote"
URL_GENSHEN_NOTE_WIDGET = "https://api-takumi-record.mihoyo.com/game_record/genshin/aapi/widget/v2"
URL_STARRAIL_NOTE_BBS = "https://api-takumi-record.mihoyo.com/game_record/app/hkrpg/api/note"
URL_STARRAIL_NOTE_WIDGET = "https://api-takumi-record.mihoyo.com/game_record/app/hkrpg/aapi/widget"
URL_CREATE_VERIFICATION = "https://bbs-api.miyoushe.com/misc/api/createVerification?is_high=true"
URL_VERIFY_VERIFICATION = "https://bbs-api.miyoushe.com/misc/api/verifyVerification"
URL_FETCH_GAME_TOKEN_QRCODE = "https://hk4e-sdk.mihoyo.com/hk4e_cn/combo/panda/qrcode/fetch"
URL_QUERY_GAME_TOKEN_QRCODE = "https://hk4e-sdk.mihoyo.com/hk4e_cn/combo/panda/qrcode/query"
URL_GET_TOKEN_BY_GAME_TOKEN = "https://api-takumi.mihoyo.com/account/ma-cn-session/app/getTokenByGameToken"
URL_GET_COOKIE_TOKEN_BY_GAME_TOKEN = "https://api-takumi.mihoyo.com/auth/api/getCookieAccountInfoByGameToken"
URL_EXCHANGE_TOKEN = "https://passport-api.mihoyo.com/account/ma-cn-session/app/exchange"
URL_HYP_CREATE_QRCODE = "https://passport-api.mihoyo.com/account/ma-cn-passport/app/createQRLogin"
URL_HYP_QUERY_QRCODE = "https://passport-api.mihoyo.com/account/ma-cn-passport/app/queryQRLoginStatus"
URL_CREATE_AUTH_TICKET = "https://passport-api.mihoyo.com/account/ma-cn-verifier/app/createAuthTicketByGameBiz"
URL_LOGIN_BY_AUTH_TICKET = "https://passport-api.mihoyo.com/account/ma-cn-passport/app/loginByAuthTicket"

APP_ID_BBS = "bll8iq97cem8"
"""米游社 App 的 x-rpc-app_id"""
APP_ID_HYP = "ddxf5dufpuyo"
"""米哈游启动器（HYP）的 x-rpc-app_id"""
HYP_VERSION = "1.3.3.182"
EXCHANGE_TOKEN_TYPE_STOKEN = 1
EXCHANGE_TOKEN_TYPE_LTOKEN = 2
EXCHANGE_TOKEN_TYPE_COOKIE_TOKEN = 4
REFRESH_COOKIES_BACKOFF = 6 * 3600
"""用 stoken 自动续期 Cookie 失败后，多久之内不再重试（秒）"""

HEADERS_WEBAPI = {
    "Host": "webapi.account.mihoyo.com",
    "Connection": "keep-alive",
    "sec-ch-ua": plugin_env.device_config.UA,
    "DNT": "1",
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_PC,
    "sec-ch-ua-mobile": "?0",
    "User-Agent": plugin_env.device_config.USER_AGENT_PC,
    "x-rpc-device_id": None,
    "Accept": "application/json, text/plain, */*",
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_PC,
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "x-rpc-client_type": "4",
    "sec-ch-ua-platform": plugin_env.device_config.UA_PLATFORM,
    "Origin": "https://user.mihoyo.com",
    "Sec-Fetch-Site": "same-site",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Referer": "https://user.mihoyo.com/",
    "Accept-Encoding": "gzip, deflate, br",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6"
}
HEADERS_PASSPORT_API = {
    "Host": "passport-api.mihoyo.com",
    "Content-Type": "application/json",
    "Accept": "*/*",
    # "x-rpc-device_fp": "",
    "x-rpc-client_type": "1",
    "x-rpc-device_id": None,
    # "x-rpc-app_id": "bll8iq97cem8",
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "x-rpc-game_biz": "bbs_cn",
    "Accept-Encoding": "gzip, deflate, br",
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_MOBILE,
    "User-Agent": plugin_env.device_config.USER_AGENT_OTHER,
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_MOBILE,
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    # 抓包时 "2.47.1"

    "x-rpc-sdk_version": "1.6.1",
    "Connection": "keep-alive",
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION
}
HEADERS_API_TAKUMI_PC = {
    "Host": "api-takumi.mihoyo.com",
    "Content-Type": "application/json;charset=utf-8",
    "Origin": "https://bbs.mihoyo.com",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": plugin_env.device_config.USER_AGENT_PC,
    "Referer": "https://bbs.mihoyo.com/",
    "Accept-Language": "zh-CN,zh-Hans;q=0.9"
}
HEADERS_API_TAKUMI_MOBILE = {
    "Host": "api-takumi.mihoyo.com",
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_MOBILE,
    "User-Agent": plugin_env.device_config.USER_AGENT_MOBILE,
    "Referer": "https://webstatic.mihoyo.com/",
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_MOBILE,
    "Origin": "https://webstatic.mihoyo.com",
    "Connection": "keep-alive",
    "x-rpc-channel": plugin_env.device_config.X_RPC_CHANNEL,
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "x-rpc-device_id": None,
    "x-rpc-client_type": "5",
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json;charset=utf-8",
    "Accept-Encoding": "gzip, deflate, br",
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION,
    "x-rpc-platform": plugin_env.device_config.X_RPC_PLATFORM,
    "DS": None
}
HEADERS_GAME_RECORD = {
    "Host": "api-takumi-record.mihoyo.com",
    "Origin": "https://webstatic.mihoyo.com",
    "Connection": "keep-alive",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": plugin_env.device_config.USER_AGENT_MOBILE,
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Referer": "https://webstatic.mihoyo.com/",
    "Accept-Encoding": "gzip, deflate, br"
}
HEADERS_BBS_API = {
    "Host": "bbs-api.mihoyo.com",
    "DS": None,
    "Accept": "*/*",
    "x-rpc-device_id": generate_device_id(),
    "x-rpc-verify_key": "bll8iq97cem8",
    "x-rpc-client_type": "1",
    "x-rpc-channel": plugin_env.device_config.X_RPC_CHANNEL,
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION,
    "Referer": "https://app.mihoyo.com",
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_MOBILE,
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "User-Agent": plugin_env.device_config.USER_AGENT_OTHER,
    "Connection": "keep-alive",
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_MOBILE
}
# 用于 createVerification/verifyVerification
HEADERS_BBS_VERIFICATION = {
    "Host": "bbs-api.miyoushe.com",
    "DS": None,
    "Accept": "*/*",
    "x-rpc-device_id": None,
    "x-rpc-verify_key": "bll8iq97cem8",
    "x-rpc-client_type": "2",
    "x-rpc-channel": plugin_env.device_config.X_RPC_CHANNEL_ANDROID,
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Accept-Encoding": "gzip",
    "Referer": "https://app.mihoyo.com",
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_ANDROID,
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "User-Agent": plugin_env.device_config.USER_AGENT_ANDROID_OTHER,
    "Connection": "Keep-Alive",
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_ANDROID,
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION_ANDROID,
    "Content-Type": "application/json; charset=UTF-8",
}
HEADERS_MYB = {
    "Host": "api-takumi.mihoyo.com",
    "Origin": "https://webstatic.mihoyo.com",
    "Connection": "keep-alive",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": plugin_env.device_config.USER_AGENT_MOBILE,
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Referer": "https://webstatic.mihoyo.com/",
    "Accept-Encoding": "gzip, deflate, br"
}
HEADERS_DEVICE = {
    "DS": None,
    "x-rpc-client_type": "2",
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION_ANDROID,
    "x-rpc-channel": plugin_env.device_config.X_RPC_CHANNEL_ANDROID,
    "x-rpc-device_id": None,
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_ANDROID,
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_ANDROID,
    "Referer": "https://app.mihoyo.com",
    "Content-Type": "application/json; charset=UTF-8",
    "Host": "bbs-api.mihoyo.com",
    "Connection": "Keep-Alive",
    "Accept-Encoding": "gzip",
    "User-Agent": plugin_env.device_config.USER_AGENT_ANDROID_OTHER
}
HEADERS_GOOD_LIST = {
    "Host":
        "api-takumi.mihoyo.com",
    "Accept":
        "application/json, text/plain, */*",
    "Origin":
        "https://user.mihoyo.com",
    "Connection":
        "keep-alive",
    "x-rpc-device_id": generate_device_id(),
    "x-rpc-client_type":
        "5",
    "User-Agent":
        plugin_env.device_config.USER_AGENT_MOBILE,
    "Referer":
        "https://user.mihoyo.com/",
    "Accept-Language":
        "zh-CN,zh-Hans;q=0.9",
    "Accept-Encoding":
        "gzip, deflate, br"
}
HEADERS_EXCHANGE = {
    "Accept":
        "application/json, text/plain, */*",
    "Accept-Encoding":
        "gzip, deflate, br",
    "Accept-Language":
        "zh-CN,zh-Hans;q=0.9",
    "Connection":
        "keep-alive",
    "Content-Type":
        "application/json",
    "Host":
        "api-takumi.miyoushe.com",
    "Origin":
        "https://webstatic.miyoushe.com",
    "Referer":
        "https://webstatic.miyoushe.com/",
    "User-Agent":
        plugin_env.device_config.USER_AGENT_MOBILE,
    "x-rpc-app_version":
        plugin_env.device_config.X_RPC_APP_VERSION,
    "x-rpc-channel":
        "appstore",
    "x-rpc-client_type":
        "1",
    "x-rpc-verify_key":
        "bll8iq97cem8",
    "x-rpc-device_fp": None,
    "x-rpc-device_id": None,
    "x-rpc-device_model":
        plugin_env.device_config.X_RPC_DEVICE_MODEL_MOBILE,
    "x-rpc-device_name":
        plugin_env.device_config.X_RPC_DEVICE_NAME_MOBILE,
    "x-rpc-sys_version":
        plugin_env.device_config.X_RPC_SYS_VERSION
}
HEADERS_ADDRESS = {
    "Host": "api-takumi.mihoyo.com",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://user.mihoyo.com",
    "Connection": "keep-alive",
    "x-rpc-device_id": None,
    "x-rpc-client_type": "5",
    "User-Agent": plugin_env.device_config.USER_AGENT_MOBILE,
    "Referer": "https://user.mihoyo.com/",
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Accept-Encoding": "gzip, deflate, br"
}
HEADERS_GENSHIN_STATUS_WIDGET = {
    "Host": "api-takumi-record.mihoyo.com",
    "DS": None,
    "Accept": "*/*",
    "x-rpc-device_id": None,
    "x-rpc-client_type": "1",
    "x-rpc-channel": "appstore",
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_MOBILE,
    "Referer": "https://app.mihoyo.com",
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_MOBILE,
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "User-Agent": plugin_env.device_config.USER_AGENT_WIDGET,
    "Connection": "keep-alive",
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION
}
HEADERS_GENSHIN_STATUS_BBS = {
    "DS": None,
    "x-rpc-device_id": None,
    "Accept": "application/json,text/plain,*/*",
    "Origin": "https://webstatic.mihoyo.com",
    "User-agent": plugin_env.device_config.USER_AGENT_ANDROID,
    "Referer": "https://webstatic.mihoyo.com/",
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "X-Requested-With": "com.mihoyo.hyperion",
    "x-rpc-client_type": "5",
    "x-rpc-tool_version": "v4.2.2-ys",
    "x-rpc-page": "v4.2.2-ys_#/ys/daily"
}

HEADERS_STARRAIL_STATUS_WIDGET = {
    "Accept": "*/*",
    "Accept-Encoding": "gzip, deflate, br",
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "User-Agent": plugin_env.device_config.USER_AGENT_WIDGET,

    # "DS": None,
    "Referer": "https://app.mihoyo.com",
    "x-rpc-app_version": plugin_env.device_config.X_RPC_APP_VERSION,
    "x-rpc-channel": plugin_env.device_config.X_RPC_CHANNEL,
    "x-rpc-client_type": "2",
    "x-rpc-page": '',
    "x-rpc-device_fp": '',
    "x-rpc-device_id": '',
    "x-rpc-device_model": plugin_env.device_config.X_RPC_DEVICE_MODEL_MOBILE,
    "x-rpc-device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_MOBILE,
    "x-rpc-sys_version": plugin_env.device_config.X_RPC_SYS_VERSION,

    "Connection": "keep-alive",
    "Host": "api-takumi-record.mihoyo.com"
}

IncorrectReturn = (KeyError, TypeError, AttributeError, IndexError, ValidationError, json.decoder.JSONDecodeError)
"""米游社API返回数据无效会触发的异常组合"""


def is_incorrect_return(exception: Exception, *addition_exceptions: Type[Exception]) -> bool:
    """
    判断是否是米游社API返回数据无效的异常
    :param exception: 异常对象
    :param addition_exceptions: 额外的异常类型，用于触发判断
    """
    """
        return exception in IncorrectReturn or
            exception.__cause__ in IncorrectReturn or
            isinstance(exception, IncorrectReturn) or
            isinstance(exception.__cause__, IncorrectReturn)
    """
    exceptions = IncorrectReturn + addition_exceptions
    return isinstance(exception, exceptions) or isinstance(exception.__cause__, exceptions)


class ApiResultHandler(MystoolModel):
    """
    API返回的数据处理器
    """
    content: Dict[str, Any]
    """API返回的JSON对象序列化以后的Dict对象"""
    data: Optional[Dict[str, Any]] = None
    """API返回的数据体"""
    message: Optional[str] = None
    """API返回的消息内容"""
    retcode: Optional[int] = None
    """API返回的状态码"""

    def __init__(self, content: Dict[str, Any]):
        super().__init__(content=content)

        self.data = self.content.get("data")

        for key in ["retcode", "status"]:
            if self.retcode is None:
                self.retcode = self.content.get(key)
                if self.retcode is None:
                    self.retcode = self.data.get(key) if self.data else None

        self.message: Optional[str] = None
        for key in ["message", "msg"]:
            if not self.message:
                self.message = self.content.get(key)
                if not self.message:
                    self.message = self.data.get(key) if self.data else None

    @property
    def success(self):
        """
        是否成功
        """
        return self.retcode == 1 or self.message in ["成功", "OK"]

    @property
    def wrong_captcha(self):
        """
        是否返回验证码错误
        """
        return self.retcode in [-201, -302] or self.message in ["验证码错误", "Captcha not match Err"]

    @property
    def login_expired(self):
        """
        是否返回登录失效
        """
        return self.retcode in [-100, 10001] or self.message in ["登录失效，请重新登录"]

    @property
    def invalid_ds(self):
        """
        Headers里的DS是否无效
        """
        # TODO 2023/4/13: 待补充状态码
        #  return True if self.retcode == -... or self.message in ["invalid request"] else False
        return self.message in ["invalid request"]


async def get_game_record(account: UserAccount, retry: bool = True) -> Tuple[BaseApiStatus, Optional[List[GameRecord]]]:
    """
    获取用户绑定的游戏账户信息，返回一个GameRecord对象的列表

    登录失效时会先尝试用 stoken 自动续期 Cookie，成功后重试一次。
    签到、便笺等流程都会先调用本函数，因此续期后的 Cookie 会被后续请求沿用。

    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    status, records = await _get_game_record_once(account, retry)
    if status.login_expired and await refresh_cookies_by_stoken(account):
        status, records = await _get_game_record_once(account, retry)
    return status, records


async def _get_game_record_once(account: UserAccount, retry: bool = True) -> Tuple[
    BaseApiStatus,
    Optional[List[GameRecord]]
]:
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_GAME_RECORD.format(account.bbs_uid), headers=HEADERS_GAME_RECORD,
                                           cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                                           timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                if api_result.login_expired:
                    logger.info(
                        f"获取用户游戏数据(GameRecord) - 用户 {account.display_name} 登录失效")
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(login_expired=True), None
                return BaseApiStatus(success=True), list(
                    map(partial(type_validate_python, GameRecord), api_result.data["list"]))
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取用户游戏数据(GameRecord) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("获取用户游戏数据(GameRecord) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def get_game_list(retry: bool = True) -> Tuple[BaseApiStatus, Optional[List[GameInfo]]]:
    """
    获取米哈游游戏的详细信息，若返回`None`说明获取失败

    :param retry: 是否允许重试
    """
    headers = HEADERS_BBS_API.copy()
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                headers["DS"] = generate_ds()
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_GAME_LIST, headers=headers, timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                return BaseApiStatus(success=True), list(
                    map(partial(type_validate_python, GameInfo), api_result.data["list"]))
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取游戏信息(GameInfo) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception(f"获取游戏信息(GameInfo) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def get_user_myb(account: UserAccount, retry: bool = True) -> Tuple[BaseApiStatus, Optional[int]]:
    """
    获取用户当前米游币数量

    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_MYB, headers=HEADERS_MYB,
                                           cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                                           timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                if api_result.login_expired:
                    logger.info(
                        f"获取用户米游币 - 用户 {account.display_name} 登录失效")
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(login_expired=True), None
                return BaseApiStatus(success=True), int(api_result.data["points"])
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"获取用户米游币 - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception(f"获取用户米游币 - 请求失败")
            return BaseApiStatus(network_error=True), None


async def device_login(account: UserAccount, retry: bool = True):
    """
    设备登录(deviceLogin)(适用于安卓设备)

    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    data = {
        "app_version": plugin_env.device_config.X_RPC_APP_VERSION,
        "device_id": account.device_id_android,
        "device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_ANDROID,
        "os_version": "30",
        "platform": "Android",
        "registration_id": "1a0018970a5c00e814d"
    }
    headers = HEADERS_DEVICE.copy()
    headers["x-rpc-device_id"] = account.device_id_android
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                body = json_body(data)
                headers["DS"] = generate_ds(body)
                async with httpx.AsyncClient() as client:
                    res = await client.post(URL_DEVICE_LOGIN, headers=headers, content=body,
                                            cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                                            timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                if api_result.login_expired:
                    logger.info(
                        f"设备登录(device_login) - 用户 {account.display_name} 登录失效")
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(login_expired=True)
                if res.json()["message"] != "OK":
                    raise ValueError
                else:
                    return BaseApiStatus(success=True)
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"设备登录(device_login) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True)
        else:
            logger.exception(f"设备登录(device_login) - 请求失败")
            return BaseApiStatus(network_error=True)


async def device_save(account: UserAccount, retry: bool = True):
    """
    设备保存(saveDevice)(适用于安卓设备)

    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    data = {
        "app_version": plugin_env.device_config.X_RPC_APP_VERSION,
        "device_id": account.device_id_android,
        "device_name": plugin_env.device_config.X_RPC_DEVICE_NAME_ANDROID,
        "os_version": "30",
        "platform": "Android",
        "registration_id": "1a0018970a5c00e814d"
    }
    headers = HEADERS_DEVICE.copy()
    headers["x-rpc-device_id"] = account.device_id_android
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                body = json_body(data)
                headers["DS"] = generate_ds(body)
                async with httpx.AsyncClient() as client:
                    res = await client.post(URL_DEVICE_SAVE, headers=headers, content=body,
                                            cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                                            timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                if api_result.login_expired:
                    logger.info(
                        f"设备保存(device_save) - 用户 {account.display_name} 登录失效")
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(login_expired=True)
                if res.json()["message"] != "OK":
                    raise ValueError
                else:
                    return BaseApiStatus(success=True)
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"设备保存(device_save) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True)
        else:
            logger.exception(f"设备保存(device_save) - 请求失败")
            return BaseApiStatus(network_error=True)


async def get_good_detail(good: Union[Good, str], retry: bool = True) -> Tuple[GetGoodDetailStatus, Optional[Good]]:
    """
    获取某商品的详细信息

    :param good: 商品对象 / 商品ID，如果指定为商品对象，则会更新商品对象的数据并返回其引用
    :param retry: 是否允许重试
    :return: 商品数据
    """
    good_id = good.goods_id if isinstance(good, Good) else good
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_CHECK_GOOD.format(good_id), timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                # -2109 商品不存在；-2105 商品已下架
                if api_result.retcode == -2109 or api_result.message == -2105:
                    return GetGoodDetailStatus(good_not_existed=True), None
                if isinstance(good, Good):
                    return GetGoodDetailStatus(success=True), good.update(api_result.data)
                else:
                    return GetGoodDetailStatus(success=True), type_validate_python(Good, api_result.data)
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"米游币商品兑换 - 获取商品详细信息: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetGoodDetailStatus(incorrect_return=True), None
        else:
            logger.exception(f"米游币商品兑换 - 获取商品详细信息: 网络请求失败")
            return GetGoodDetailStatus(network_error=True), None


async def get_good_games(retry: bool = True) -> Tuple[BaseApiStatus, Optional[List[Tuple[str, str]]]]:
    """
    获取商品分区列表

    :param retry: 是否允许重试
    :return: (商品分区全名, 字母简称) 的列表
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_GOOD_LIST.format(page=1,
                                                                game=""),
                                           headers=HEADERS_GOOD_LIST,
                                           timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                return BaseApiStatus(success=True), list(map(lambda x: (x["name"], x["key"]), api_result.data["games"]))
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"米游币商品兑换 - 获取商品列表: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("米游币商品兑换 - 获取商品列表: 网络请求失败")
            return BaseApiStatus(network_error=True), None


async def get_good_list(game: str = "", retry: bool = True) -> Tuple[
    BaseApiStatus,
    Optional[List[Good]]
]:
    """
    获取商品信息列表

    :param game: 游戏简称（默认为空，即获取所有游戏的商品）
    :param retry: 是否允许重试
    :return: 商品信息列表
    """
    good_list = []
    page = 1

    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_GOOD_LIST.format(page=page,
                                                                game=game), headers=HEADERS_GOOD_LIST,
                                           timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                goods = map(partial(type_validate_python, Good), api_result.data["list"])
                # 判断是否已经读完所有商品
                if not goods:
                    break
                else:
                    good_list += goods
                page += 1
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取商品信息列表 - 获取商品列表: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("获取商品信息列表 - 获取商品列表: 网络请求失败")
            return BaseApiStatus(network_error=True), None

    return BaseApiStatus(success=True), good_list


async def get_address(account: UserAccount, retry: bool = True) -> Tuple[BaseApiStatus, Optional[List[Address]]]:
    """
    获取用户的地址数据

    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    headers = HEADERS_ADDRESS.copy()
    headers["x-rpc-device_id"] = account.device_id_ios
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(URL_ADDRESS.format(
                        round(time.time() * 1000)), headers=headers,
                        cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                        timeout=plugin_config.preference.timeout)
                    api_result = ApiResultHandler(res.json())
                    if api_result.login_expired:
                        logger.info(
                            f"获取地址数据 - 用户 {account.display_name} 登录失效")
                        logger.debug(f"网络请求返回: {res.text}")
                        return BaseApiStatus(login_expired=True), None
                address_list = list(map(partial(type_validate_python, Address), api_result.data["list"]))
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取地址数据 - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("获取地址数据 - 请求失败")
            return BaseApiStatus(network_error=True), None
    return BaseApiStatus(success=True), address_list


async def check_registrable(phone_number: int, keep_client: bool = False, retry: bool = True) -> Tuple[
    BaseApiStatus,
    Optional[bool],
    str,
    Optional[httpx.AsyncClient]
]:
    """
    检查用户是否可以注册

    :param keep_client: httpx.AsyncClient 连接是否需要关闭
    :param phone_number: 手机号
    :param retry: 是否允许重试
    :return: (API返回状态, 用户是否可以注册, 设备ID, httpx.AsyncClient连接对象)
    """
    headers = HEADERS_WEBAPI.copy()
    device_id = generate_device_id()
    headers["x-rpc-device_id"] = device_id

    async def request():
        """
        发送请求的闭包函数
        """
        time_now = round(time.time() * 1000)
        # await client.options(URL_REGISTRABLE.format(mobile=phone_number, t=time_now),
        #                      headers=headers, timeout=conf.preference.timeout)
        return await client.get(URL_REGISTRABLE.format(mobile=phone_number, t=time_now),
                                headers=headers, timeout=plugin_config.preference.timeout)

    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                if keep_client:
                    client = httpx.AsyncClient()
                else:
                    async with httpx.AsyncClient() as client:
                        res = await request()
                res = await request()
                api_result = ApiResultHandler(res.json())
                return BaseApiStatus(success=True), bool(api_result.data["is_registable"]), device_id, client
    except tenacity.RetryError as e:
        if keep_client:
            await client.aclose()
        if is_incorrect_return(e):
            logger.exception(f"检查用户 {phone_number} 是否可以注册 - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None, device_id, client
        else:
            logger.exception(f"检查用户 {phone_number} 是否可以注册 - 请求失败")
            return BaseApiStatus(network_error=True), None, device_id, None


async def create_mmt(client: Optional[httpx.AsyncClient] = None,
                     use_v4: bool = True,
                     device_id: str = None,
                     retry: bool = True) -> Tuple[
    BaseApiStatus,
    Optional[MmtData],
    str,
    Optional[httpx.AsyncClient]
]:
    """
    发送短信验证前所需的人机验证任务申请

    :param client: httpx.AsyncClient 连接
    :param use_v4: 是否使用极验第四代人机验证
    :param device_id: 设备 ID
    :param retry: 是否允许重试
    :return: (API返回状态, 人机验证任务数据, 设备ID, httpx.AsyncClient连接对象)
    """
    headers = HEADERS_WEBAPI.copy()
    device_id = device_id or generate_device_id()
    headers["x-rpc-device_id"] = device_id
    if use_v4:
        headers.setdefault("x-rpc-source", "accountWebsite")

    async def request():
        """
        发送请求的闭包函数
        """
        time_now = round(time.time() * 1000)
        # await client.options(URL_CREATE_MMT.format(now=time_now, t=time_now),
        #                      headers=headers, timeout=conf.preference.timeout)
        return await client.get(URL_CREATE_MMT.format(now=time_now, t=time_now),
                                headers=headers, timeout=plugin_config.preference.timeout)

    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                if client:
                    res = await request()
                else:
                    async with httpx.AsyncClient() as client:
                        res = await request()
                api_result = ApiResultHandler(res.json())
                return BaseApiStatus(success=True), type_validate_python(MmtData, api_result.data["mmt_data"]), device_id, client
    except tenacity.RetryError as e:
        if client:
            await client.aclose()
        if is_incorrect_return(e):
            logger.exception("获取短信验证-人机验证任务(create_mmt) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None, device_id, client
        else:
            logger.exception("获取短信验证-人机验证任务(create_mmt) - 请求失败")
            return BaseApiStatus(network_error=True), None, device_id, None


async def create_mobile_captcha(phone_number: str,
                                mmt_data: MmtData,
                                geetest_result: Union[GeetestResult, GeetestResultV4] = None,
                                client: Optional[httpx.AsyncClient] = None,
                                use_v4: bool = True,
                                device_id: str = None,
                                retry: bool = True
                                ) -> Tuple[CreateMobileCaptchaStatus, Optional[httpx.AsyncClient]]:
    """
    发送短信验证码，可尝试不传入 geetest_result，即不进行人机验证

    :param phone_number: 手机号
    :param mmt_data: 人机验证任务数据
    :param geetest_result: 人机验证结果数据
    :param client: httpx.AsyncClient 连接
    :param use_v4: 是否使用极验第四代人机验证
    :param device_id: 设备ID
    :param retry: 是否允许重试
    """
    headers = HEADERS_WEBAPI.copy()
    headers["x-rpc-device_id"] = device_id or generate_device_id()
    if use_v4 and isinstance(geetest_result, GeetestResultV4):
        content = {
            "action_type": "login",
            "mmt_key": mmt_data.mmt_key,
            "geetest_v4_data": model_dump(geetest_result, exclude_unset=True),
            "mobile": phone_number,
            "t": str(round(time.time() * 1000))
        }
    elif geetest_result:
        content = {
            "action_type": "login",
            "mmt_key": mmt_data.mmt_key,
            "geetest_challenge": mmt_data.challenge,
            "geetest_validate": geetest_result.validate,
            "geetest_seccode": geetest_result.seccode,
            "mobile": phone_number,
            "t": round(time.time() * 1000)
        }
    else:
        content = {
            "action_type": "login",
            "mmt_key": mmt_data.mmt_key,
            "mobile": phone_number,
            "t": round(time.time() * 1000)
        }

    async def request():
        """
        发送请求的闭包函数
        """
        return await client.post(URL_CREATE_MOBILE_CAPTCHA,
                                 params=content,
                                 headers=headers,
                                 timeout=plugin_config.preference.timeout)

    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                if client and not client.is_closed:
                    res = await request()
                else:
                    async with httpx.AsyncClient() as client:
                        res = await request()
                api_result = ApiResultHandler(res.json())
                if api_result.success:
                    return CreateMobileCaptchaStatus(success=True), client
                elif api_result.wrong_captcha:
                    return CreateMobileCaptchaStatus(incorrect_geetest=True), client
                elif api_result.retcode == -217:
                    return CreateMobileCaptchaStatus(not_registered=True), client
                elif api_result.retcode == -103:
                    return CreateMobileCaptchaStatus(invalid_phone_number=True), client
                elif api_result.retcode == -213:
                    return CreateMobileCaptchaStatus(too_many_requests=True), client
                else:
                    return CreateMobileCaptchaStatus(), client
    except tenacity.RetryError as e:
        if client:
            await client.aclose()
        if is_incorrect_return(e):
            logger.exception("发送短信验证码 - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return CreateMobileCaptchaStatus(incorrect_return=True), client
        else:
            logger.exception("发送短信验证码 - 请求失败")
            return CreateMobileCaptchaStatus(network_error=True), None


async def get_login_ticket_by_captcha(phone_number: str,
                                      captcha: int,
                                      device_id: str = None,
                                      client: Optional[httpx.AsyncClient] = None,
                                      retry: bool = True) -> \
        Tuple[
            GetCookieStatus, Optional[BBSCookies]]:
    """
    通过短信验证码获取 login_ticket

    :param phone_number: 手机号
    :param captcha: 短信验证码
    :param device_id: 设备ID
    :param client: httpx.AsyncClient 连接
    :param retry: 是否允许重试

    >>> import asyncio
    >>> coroutine = get_cookie_token_by_captcha("12345678910", 123456)
    >>> assert asyncio.new_event_loop().run_until_complete(coroutine)[0].incorrect_captcha is True
    """

    headers = HEADERS_WEBAPI.copy()
    headers["x-rpc-device_id"] = device_id or generate_device_id()
    params = {
        "mobile": phone_number,
        "mobile_captcha": captcha,
        "source": "user.mihoyo.com",
        "t": round(time.time() * 1000),
    }
    encoded_params = urlencode(params)

    async def request():
        """
        发送请求的闭包函数
        """
        # TODO 还需要进一步简化代码
        return await client.post(URL_LOGIN_TICKET_BY_CAPTCHA,
                                 headers=headers,
                                 content=encoded_params,
                                 timeout=plugin_config.preference.timeout
                                 )

    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                if client is not None:
                    res = await request()
                else:
                    async with httpx.AsyncClient() as client:
                        res = await request()
                api_result = ApiResultHandler(res.json())
                if api_result.success:
                    cookies = type_validate_python(BBSCookies, dict_from_cookiejar(
                        res.cookies.jar))
                    if not cookies.login_ticket:
                        return GetCookieStatus(missing_login_ticket=True), None
                    else:
                        if client:
                            await client.aclose()
                        return GetCookieStatus(success=True), cookies
                elif api_result.wrong_captcha:
                    logger.info(
                        "通过短信验证码获取 login_ticket - 验证码错误，但你可以再次尝试登录")
                    return GetCookieStatus(incorrect_captcha=True), None
                else:
                    raise IncorrectReturn
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"通过短信验证码获取 login_ticket: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception(f"通过短信验证码获取 login_ticket: 网络请求失败")
            return GetCookieStatus(network_error=True), None


async def get_multi_token_by_login_ticket(cookies: BBSCookies, retry: bool = True) -> Tuple[
    GetCookieStatus,
    Optional[BBSCookies]
]:
    """
    通过 login_ticket 获取 `stoken 和 ltoken

    :param cookies: 米游社Cookies，需要包含 login_ticket 和 bbs_uid
    :param retry: 是否允许重试
    """
    if not cookies.login_ticket:
        return GetCookieStatus(missing_login_ticket=True), None
    elif not cookies.bbs_uid:
        return GetCookieStatus(missing_bbs_uid=True), None
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.get(
                        URL_MULTI_TOKEN_BY_LOGIN_TICKET.format(cookies.login_ticket, cookies.bbs_uid),
                        headers=HEADERS_API_TAKUMI_PC,
                        timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                if api_result.login_expired:
                    logger.warning(f"通过 login_ticket 获取 stoken: 登录失效")
                    return GetCookieStatus(login_expired=True), None
                else:
                    cookies.stoken = list(filter(
                        lambda x: x["name"] == "stoken", api_result.data["list"]))[0]["token"]
                    cookies.ltoken = list(filter(
                        lambda x: x["name"] == "ltoken", api_result.data["list"]))[0]["token"]
                    return GetCookieStatus(success=True), cookies
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"通过 login_ticket 获取 stoken: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception(f"通过 login_ticket 获取 stoken: 网络请求失败")
            return GetCookieStatus(network_error=True), None


async def get_cookie_token_by_captcha(phone_number: str, captcha: int, retry: bool = True) -> Tuple[
    GetCookieStatus,
    Optional[BBSCookies]
]:
    """
    通过短信验证码获取 cookie_token

    :param phone_number: 手机号
    :param captcha: 验证码
    :param retry: 是否允许重试

    >>> import asyncio
    >>> coroutine = get_cookie_token_by_captcha("12345678910", 123456)
    >>> assert asyncio.new_event_loop().run_until_complete(coroutine)[0].incorrect_captcha is True
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.post(URL_COOKIE_TOKEN_BY_CAPTCHA,
                                            headers=HEADERS_API_TAKUMI_PC,
                                            json={
                                                "is_bh2": False,
                                                "mobile": phone_number,
                                                "captcha": str(captcha),
                                                "action_type": "login",
                                                "token_type": 6
                                            },
                                            timeout=plugin_config.preference.timeout
                                            )
                api_result = ApiResultHandler(res.json())
                if api_result.wrong_captcha:
                    logger.info(f"登录米哈游账号 - 验证码错误")
                    return GetCookieStatus(incorrect_captcha=True), None
                else:
                    cookies = type_validate_python(BBSCookies, dict_from_cookiejar(res.cookies.jar))
                    if not cookies.cookie_token:
                        return GetCookieStatus(missing_cookie_token=True), None
                    elif not cookies.bbs_uid:
                        return GetCookieStatus(missing_bbs_uid=True), None
                    else:
                        return GetCookieStatus(success=True), cookies
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"通过短信验证码获取 cookie_token: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception(f"通过短信验证码获取 cookie_token: 网络请求失败")
            return GetCookieStatus(network_error=True), None


async def get_login_ticket_by_password(account: str, password: str, mmt_data: MmtData, geetest_result: GeetestResult,
                                       retry: bool = True) -> Tuple[GetCookieStatus, Optional[BBSCookies]]:
    """
    使用密码登录获取login_ticket

    :param account: 账号
    :param password: 密码
    :param mmt_data: GEETEST验证任务数据
    :param geetest_result: GEETEST验证结果数据
    :param retry: 是否允许重试
    """
    headers = HEADERS_WEBAPI.copy()
    headers["x-rpc-device_id"] = generate_device_id()
    params = {
        "account": account,
        "password": password,
        "is_crypto": False,
        "mmt_key": mmt_data.mmt_key,
        "geetest_challenge": mmt_data.challenge,
        "geetest_validate": geetest_result.validate,
        "geetest_seccode": geetest_result.seccode,
        "source": "user.mihoyo.com",
        "t": round(time.time() * 1000)
    }
    encoded_params = urlencode(params)
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_LOGIN_TICKET_BY_PASSWORD,
                        content=encoded_params,
                        headers=headers,
                        timeout=plugin_config.preference.timeout
                    )
                cookies = type_validate_python(BBSCookies, dict_from_cookiejar(res.cookies.jar))
                api_result = ApiResultHandler(res.json())
                if api_result.success:
                    return GetCookieStatus(success=True), cookies
                elif api_result.wrong_captcha:
                    logger.warning(f"使用密码登录获取login_ticket - 图片验证码失败")
                    return GetCookieStatus(incorrect_captcha=True), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"使用密码登录获取login_ticket - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception("使用密码登录获取login_ticket - 请求失败")
            return GetCookieStatus(network_error=True), None


def _passport_app_headers(body: str, device_id: str, device_fp: str) -> Dict[str, str]:
    """passport-api 中以米游社 App 身份调用的接口（exchange、loginByAuthTicket）所用的 Headers"""
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "x-rpc-app_id": APP_ID_BBS,
        "x-rpc-client_type": "2",
        "x-rpc-device_id": device_id,
        "x-rpc-device_fp": device_fp,
        "x-rpc-device_name": "OnePlus%20PHK110",
        "x-rpc-device_model": "PHK110",
        "x-rpc-sys_version": "16",
        "x-rpc-game_biz": "bbs_cn",
        "x-rpc-app_version": "2.102.1",
        "x-rpc-sdk_version": "2.44.0",
        "x-rpc-account_version": "2.44.0",
        "x-rpc-lifecycle_id": str(uuid.uuid4()),
        "DS": generate_passport_ds(body),
        "User-Agent": "okhttp/4.9.3",
    }


def _hyp_headers(device_id: str, device_fp: Optional[str] = None) -> Dict[str, str]:
    """passport-api 中以米哈游启动器（HYP）身份调用的接口所用的 Headers"""
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "x-rpc-app_id": APP_ID_HYP,
        "x-rpc-client_type": "3",
        "x-rpc-device_id": device_id,
        "User-Agent": f"HYPContainer/{HYP_VERSION}",
    }
    if device_fp:
        headers.update({
            "x-rpc-game_biz": "hyp_cn",
            "x-rpc-sdk_version": "2.55.2",
            "x-rpc-device_fp": device_fp,
        })
    return headers


def _parse_passport_token(api_result: "ApiResultHandler") -> Tuple[str, str, str]:
    """从 passport 接口返回中取出 (token, aid, mid)，缺失的字段为空字符串"""
    data = api_result.data or {}
    token = (data.get("token") or {}).get("token") or ""
    user_info = data.get("user_info") or {}
    return token, str(user_info.get("aid") or ""), str(user_info.get("mid") or "")


async def exchange_token_by_stoken(
        cookies: BBSCookies,
        dst_token_type: int,
        device_id: Optional[str] = None,
        device_fp: Optional[str] = None,
        retry: bool = True
) -> Tuple[GetCookieStatus, Optional[Tuple[str, str, str]]]:
    """
    用 stoken_v2 + mid 通过 passport exchange 接口换取其他类型的凭据（米游社 App 现行的方式）

    :param cookies: 米游社Cookies，需要包含 stoken_v2 和 mid
    :param dst_token_type: 目标凭据类型，见 ``EXCHANGE_TOKEN_TYPE_*``
    :param device_id: X_RPC_DEVICE_ID
    :param device_fp: X_RPC_DEVICE_FP
    :param retry: 是否允许重试
    :return: 成功时返回 ``(token, aid, mid)``
    """
    if not cookies.stoken_v2:
        return GetCookieStatus(missing_stoken_v2=True), None
    if not cookies.mid:
        return GetCookieStatus(missing_mid=True), None
    body = json_body({
        "src_token": {"token": cookies.stoken_v2, "token_type": EXCHANGE_TOKEN_TYPE_STOKEN},
        "mid": cookies.mid,
        "dst_token_type": dst_token_type,
    })
    device_id = device_id or generate_device_id()
    device_fp = device_fp or generate_fp_locally()
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_EXCHANGE_TOKEN,
                        content=body,
                        headers=_passport_app_headers(body, device_id, device_fp),
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    token, aid, mid = _parse_passport_token(api_result)
                    if not token:
                        logger.warning(f"通过 stoken 换取凭据(type={dst_token_type}): 返回中没有 token")
                        return GetCookieStatus(incorrect_return=True), None
                    return GetCookieStatus(success=True), (token, aid, mid)
                logger.warning(f"通过 stoken 换取凭据(type={dst_token_type}) 失败: "
                               f"retcode={api_result.retcode} message={api_result.message}")
                if api_result.login_expired:
                    return GetCookieStatus(login_expired=True), None
                return GetCookieStatus(incorrect_return=True), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"通过 stoken 换取凭据(type={dst_token_type}): 服务器没有正确返回")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception(f"通过 stoken 换取凭据(type={dst_token_type}): 网络请求失败")
            return GetCookieStatus(network_error=True), None


async def get_cookie_token_by_stoken(
        cookies: BBSCookies,
        device_id: str = None,
        retry: bool = True,
        device_fp: Optional[str] = None
) -> Tuple[GetCookieStatus, Optional[BBSCookies]]:
    """
    通过 stoken_v2 和 mid 换取 cookie_token（v2），结果直接写入传入的 cookies 对象

    :param cookies: 米游社Cookies，需要包含 stoken_v2 和 mid
    :param device_id: X_RPC_DEVICE_ID
    :param retry: 是否允许重试
    :param device_fp: X_RPC_DEVICE_FP

    >>> import asyncio
    >>> coroutine = get_cookie_token_by_stoken(BBSCookies())
    >>> assert asyncio.new_event_loop().run_until_complete(coroutine)[0].success is False
    """
    status, ret = await exchange_token_by_stoken(cookies, EXCHANGE_TOKEN_TYPE_COOKIE_TOKEN, device_id, device_fp,
                                                 retry)
    if not status:
        return status, None
    token, aid, mid = ret
    if not cookies.bbs_uid and aid:
        cookies.bbs_uid = aid
    mid = mid or cookies.mid
    cookies.cookie_token = token
    if token.startswith("v2_"):
        cookies.cookie_token_v2 = token
        cookies.account_id_v2 = cookies.bbs_uid
        cookies.account_mid_v2 = mid
    return GetCookieStatus(success=True), cookies


_refresh_failed_at: Dict[str, float] = {}
"""自动续期 Cookie 失败的时间，键为米游社 UID"""


async def refresh_cookies_by_stoken(account: UserAccount, force: bool = False) -> GetCookieStatus:
    """
    用账户保存的 stoken_v2 + mid 重新换取 cookie_token 和 ltoken，并保存插件数据

    用于米游社停用旧版 cookie_token 后自动恢复，无需用户重新扫码。失败后 ``REFRESH_COOKIES_BACKOFF`` 秒内不再重试。

    :param account: 用户账户数据
    :param force: 忽略失败退避（例如刚扫码登录时）
    """
    bbs_uid = account.bbs_uid or ""
    failed_at = _refresh_failed_at.get(bbs_uid)
    if not force and failed_at and time.time() - failed_at < REFRESH_COOKIES_BACKOFF:
        return GetCookieStatus(login_expired=True)

    device_id = account.device_id_android or generate_device_id()
    device_fp = account.device_fp or generate_fp_locally()
    status, _ = await get_cookie_token_by_stoken(account.cookies, device_id, device_fp=device_fp)
    if not status:
        _refresh_failed_at[bbs_uid] = time.time()
        logger.warning(f"用户 {account.display_name} 用 stoken 续期 cookie_token 失败，需要重新登录")
        return status
    lt_status, _ = await get_ltoken_by_stoken(account.cookies, device_id, device_fp=device_fp)
    if not lt_status:
        logger.warning(f"用户 {account.display_name} 用 stoken 续期 ltoken 失败，仅更新了 cookie_token")
    _refresh_failed_at.pop(bbs_uid, None)
    PluginDataManager.write_plugin_data()
    logger.success(f"用户 {account.display_name} 已用 stoken 续期 cookie_token / ltoken")
    return GetCookieStatus(success=True)


async def get_stoken_v2_by_v1(cookies: BBSCookies, device_id: str = None, retry: bool = True) -> Tuple[
    GetCookieStatus,
    Optional[BBSCookies]
]:
    """
    通过 stoken_v1 获取 stoken_v2 以及 mid

    :param cookies: 米游社Cookies，需要包含 stoken_v1
    :param device_id: X_RPC_DEVICE_ID
    :param retry: 是否允许重试

    >>> import asyncio
    >>> coroutine = get_stoken_v2_by_v1(BBSCookies())
    >>> assert asyncio.new_event_loop().run_until_complete(coroutine)[0].success is False
    """
    headers = HEADERS_PASSPORT_API.copy()
    headers["x-rpc-device_id"] = device_id or generate_device_id()
    headers.setdefault("x-rpc-aigis", "")
    headers.setdefault("x-rpc-app_id", "bll8iq97cem8")

    if not cookies.stoken_v1:
        return GetCookieStatus(missing_stoken_v1=True), None
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    headers.setdefault("DS", generate_ds(salt=plugin_env.salt_config.SALT_PROD))
                    res = await client.post(
                        URL_STOKEN_V2_BY_V1,
                        cookies={"stoken": cookies.stoken_v1, "stuid": cookies.bbs_uid},
                        headers=headers,
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.success:
                    cookies.stoken_v2 = api_result.data["token"]["token"]
                    cookies.mid = api_result.data["user_info"]["mid"]
                    if not cookies.bbs_uid:
                        cookies.bbs_uid = api_result.data["user_info"]["aid"]
                    return GetCookieStatus(success=True), cookies
                elif api_result.login_expired:
                    logger.warning(f"通过 stoken_v1 获取 stoken_v2: 登录失效")
                    return GetCookieStatus(login_expired=True), None
                else:
                    raise IncorrectReturn

    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("通过 stoken_v1 获取 stoken_v2: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception("通过 stoken_v1 获取 stoken_v2: 网络请求失败")
            return GetCookieStatus(network_error=True), None


async def get_ltoken_by_stoken(
        cookies: BBSCookies,
        device_id: str = None,
        retry: bool = True,
        device_fp: Optional[str] = None
) -> Tuple[GetCookieStatus, Optional[BBSCookies]]:
    """
    通过 stoken_v2 和 mid 换取 ltoken（v2），结果直接写入传入的 cookies 对象

    :param cookies: 米游社Cookies，需要包含 stoken_v2 和 mid
    :param device_id: X_RPC_DEVICE_ID
    :param retry: 是否允许重试
    :param device_fp: X_RPC_DEVICE_FP

    >>> import asyncio
    >>> coroutine = get_ltoken_by_stoken(BBSCookies())
    >>> assert asyncio.new_event_loop().run_until_complete(coroutine)[0].success is False
    """
    status, ret = await exchange_token_by_stoken(cookies, EXCHANGE_TOKEN_TYPE_LTOKEN, device_id, device_fp, retry)
    if not status:
        return status, None
    token, aid, mid = ret
    if not cookies.bbs_uid and aid:
        cookies.bbs_uid = aid
    mid = mid or cookies.mid
    cookies.ltoken = token
    if token.startswith("v2_"):
        cookies.ltoken_v2 = token
        cookies.ltuid_v2 = cookies.bbs_uid
        cookies.ltmid_v2 = mid
    return GetCookieStatus(success=True), cookies


async def get_device_fp(device_id: str, retry: bool = True) -> Tuple[GetFpStatus, Optional[str]]:
    """
    获取 x-rpc-device_fp

    :param device_id: x-rpc-device_id 的值
    :param retry: 是否允许重试

    >>> import asyncio
    >>> coroutine = get_device_fp(generate_device_id())
    >>> assert asyncio.new_event_loop().run_until_complete(coroutine)[0].success is True
    """
    content = {
        "seed_id": generate_seed_id(),
        "device_id": device_id.lower(),
        "platform": "5",
        "seed_time": str(int(time.time() * 1000)),
        "ext_fields": "{\"userAgent\":\"Mozilla/5.0 (iPhone; CPU iPhone OS 16_2 like Mac OS X) AppleWebKit/605.1.15 "
                      f"(KHTML, like Gecko) miHoYoBBS/{plugin_env.device_config.X_RPC_APP_VERSION}\",\"browserScreenSize"
                      "\":243750,\"maxTouchPoints\":5,"
                      "\"isTouchSupported\":true,\"browserLanguage\":\"zh-CN\",\"browserPlat\":\"iPhone\","
                      "\"browserTimeZone\":\"Asia/Shanghai\",\"webGlRender\":\"Apple GPU\",\"webGlVendor\":\"Apple "
                      "Inc.\",\"numOfPlugins\":0,\"listOfPlugins\":\"unknown\",\"screenRatio\":3,"
                      "\"deviceMemory\":\"unknown\",\"hardwareConcurrency\":\"4\",\"cpuClass\":\"unknown\","
                      "\"ifNotTrack\":\"unknown\",\"ifAdBlock\":0,\"hasLiedResolution\":1,\"hasLiedOs\":0,"
                      "\"hasLiedBrowser\":0}",
        "app_name": "account_cn",
        "device_fp": generate_fp_locally()
    }
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_GET_DEVICE_FP,
                        json=content,
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.data["code"] == 403 or api_result.data["msg"] == "传入的参数有误":
                    logger.error("传入的参数有误")
                    return GetFpStatus(invalid_arguments=True), None
                elif api_result.success:
                    device_fp = api_result.data["device_fp"]
                    if not device_fp:
                        logger.error("获取 x-rpc-device_fp: 服务器返回的 device_fp 为空")
                        return GetFpStatus(incorrect_return=True), None
                    return GetFpStatus(success=True), device_fp

    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取 x-rpc-device_fp: 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return GetFpStatus(incorrect_return=True), None
        else:
            logger.exception("获取 x-rpc-device_fp: 网络请求失败")
            return GetFpStatus(network_error=True), None


async def good_exchange(plan: ExchangePlan) -> Tuple[ExchangeStatus, Optional[ExchangeResult]]:
    """
    执行米游币商品兑换

    :param plan: 兑换计划
    """
    headers = HEADERS_EXCHANGE
    headers["x-rpc-device_id"] = plan.account.device_id_ios
    headers["x-rpc-device_fp"] = plan.account.device_fp or generate_fp_locally()
    content = {
        "app_id": 1,
        "point_sn": "myb",
        "goods_id": plan.good.goods_id,
        "exchange_num": 1
    }
    if plan.address is not None:
        content.setdefault("address_id", plan.address.id)
    if plan.game_record is not None:
        content.setdefault("uid", plan.game_record.game_role_id)
        # 例: cn_gf01
        content.setdefault("region", plan.game_record.region)
        # 例: hk4e_cn
        content.setdefault("game_biz", plan.good.game_biz)
    start_time = 0
    try:
        start_time = time.time()
        async with httpx.AsyncClient() as client:
            res = await client.post(
                URL_EXCHANGE, headers=headers, json=content,
                cookies=plan.account.cookies.to_dict(cookie_type=True),
                timeout=plugin_config.preference.timeout)
        api_result = ApiResultHandler(res.json())
        if api_result.login_expired:
            logger.info(
                f"米游币商品兑换 - 执行兑换: 用户 {plan.account.display_name} 登录失效 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(login_expired=True), None
        if api_result.success:
            logger.info(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 兑换成功！可以自行确认 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(success=True), ExchangeResult(result=True, return_data=res.json(), plan=plan)
        else:
            logger.info(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 兑换失败，可以自行确认 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(success=True), ExchangeResult(result=False, return_data=res.json(), plan=plan)
    except Exception as e:
        if is_incorrect_return(e):
            logger.error(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 服务器没有正确返回 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(incorrect_return=True), None
        else:
            logger.exception(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 请求失败 - 请求发送时间: {start_time}")
            return ExchangeStatus(network_error=True), None


def good_exchange_sync(plan: ExchangePlan) -> Tuple[ExchangeStatus, Optional[ExchangeResult]]:
    """
    执行米游币商品兑换

    :param plan: 兑换计划
    """
    headers = HEADERS_EXCHANGE
    headers["x-rpc-device_id"] = plan.account.device_id_ios
    headers["x-rpc-device_fp"] = plan.account.device_fp or generate_fp_locally()
    content = {
        "app_id": 1,
        "point_sn": "myb",
        "goods_id": plan.good.goods_id,
        "exchange_num": 1
    }
    if plan.address is not None:
        content.setdefault("address_id", plan.address.id)
    if plan.game_record is not None:
        content.setdefault("uid", plan.game_record.game_role_id)
        # 例: cn_gf01
        content.setdefault("region", plan.game_record.region)
        # 例: hk4e_cn
        content.setdefault("game_biz", plan.good.game_biz)
    start_time = 0
    try:
        start_time = time.time()
        with httpx.Client() as client:
            res = client.post(
                URL_EXCHANGE, headers=headers, json=content,
                cookies=plan.account.cookies.to_dict(cookie_type=True),
                timeout=plugin_config.preference.timeout)
        api_result = ApiResultHandler(res.json())
        if api_result.login_expired:
            logger.info(
                f"米游币商品兑换 - 执行兑换: 用户 {plan.account.display_name} 登录失效 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(login_expired=True), None
        if api_result.success:
            logger.info(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 兑换成功！可以自行确认 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(success=True), ExchangeResult(result=True, return_data=res.json(), plan=plan)
        else:
            logger.info(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 兑换失败，可以自行确认 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(success=True), ExchangeResult(result=False, return_data=res.json(), plan=plan)
    except Exception as e:
        if is_incorrect_return(e):
            logger.error(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 服务器没有正确返回 - 请求发送时间: {start_time}")
            logger.debug(f"网络请求返回: {res.text}")
            return ExchangeStatus(incorrect_return=True), None
        else:
            logger.exception(
                f"米游币商品兑换: 用户 {plan.account.display_name} 商品 {plan.good.goods_id} 请求失败 - 请求发送时间: {start_time}")
            return ExchangeStatus(network_error=True), None


async def genshin_note(account: UserAccount) -> Tuple[
    Union[BaseApiStatus, GenshinNoteStatus],
    Optional[GenshinNote]
]:
    """
    获取原神实时便笺

    :param account: 用户账户数据
    """
    game_record_status, records = await get_game_record(account)
    if not game_record_status:
        return GenshinNoteStatus(game_record_failed=True), None
    game_list_status, game_list = await get_game_list()
    if not game_list_status:
        return GenshinNoteStatus(game_list_failed=True), None
    game_filter = filter(lambda x: x.en_name == 'ys', game_list)
    game_info = next(game_filter, None)
    if not game_info:
        return GenshinNoteStatus(no_genshin_account=True), None
    else:
        game_id = game_info.id
    flag = True
    for record in records:
        if record.game_id == game_id:
            try:
                flag = False
                params = {"role_id": record.game_role_id, "server": record.region}
                headers = HEADERS_GENSHIN_STATUS_BBS.copy()
                headers["x-rpc-device_id"] = account.device_id_android
                headers["x-rpc-device_fp"] = account.device_id_android or generate_fp_locally()
                async for attempt in get_async_retry(False):
                    with attempt:
                        headers["DS"] = generate_ds(
                            params={"role_id": record.game_role_id, "server": record.region})
                        async with httpx.AsyncClient() as client:
                            res = await client.get(
                                URL_GENSHEN_NOTE_BBS,
                                headers=headers,
                                cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                                params=params,
                                timeout=plugin_config.preference.timeout
                            )
                        api_result = ApiResultHandler(res.json())
                        if api_result.login_expired:
                            logger.info(
                                f"原神实时便笺: 用户 {account.display_name} 登录失效")
                            logger.debug(f"网络请求返回: {res.text}")
                            return GenshinNoteStatus(login_expired=True), None

                        if api_result.invalid_ds:
                            logger.info(
                                f"原神实时便笺: 用户 {account.display_name} DS 校验失败")
                            logger.debug(f"网络请求返回: {res.text}")
                        if api_result.retcode == 1034:
                            logger.info(
                                f"原神实时便笺: 用户 {account.display_name} 可能被验证码阻拦")
                            logger.debug(f"网络请求返回: {res.text}")
                        if not api_result.success:
                            headers["DS"] = generate_ds()
                            headers["x-rpc-device_id"] = account.device_id_ios
                            async with httpx.AsyncClient() as client:
                                res = await client.get(
                                    URL_GENSHEN_NOTE_WIDGET,
                                    headers=headers,
                                    cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                                    timeout=plugin_config.preference.timeout
                                )
                            api_result = ApiResultHandler(res.json())
                            return GenshinNoteStatus(success=True), \
                                type_validate_python(GenshinNote, api_result.data)
                        return GenshinNoteStatus(success=True), type_validate_python(GenshinNote, api_result.data)
            except tenacity.RetryError as e:
                if is_incorrect_return(e):
                    logger.exception(f"原神实时便笺: 服务器没有正确返回")
                    logger.debug(f"网络请求返回: {res.text}")
                    return GenshinNoteStatus(incorrect_return=True), None
                else:
                    logger.exception(f"原神实时便笺: 请求失败")
                    return GenshinNoteStatus(network_error=True), None
    if flag:
        return GenshinNoteStatus(no_genshin_account=True), None


async def starrail_note(account: UserAccount) -> Tuple[
    Union[BaseApiStatus, StarRailNoteStatus],
    Optional[StarRailNote]
]:
    """
    获取崩铁实时便笺

    :param account: 用户账户数据
    """
    game_record_status, records = await get_game_record(account)
    if not game_record_status:
        return StarRailNoteStatus(game_record_failed=True), None
    game_list_status, game_list = await get_game_list()
    if not game_list_status:
        return StarRailNoteStatus(game_list_failed=True), None
    game_filter = filter(lambda x: x.en_name == 'sr', game_list)
    game_info = next(game_filter, None)
    if not game_info:
        return StarRailNoteStatus(no_starrail_account=True), None
    else:
        game_id = game_info.id
    flag = True
    for record in records:
        if record.game_id == game_id:
            try:
                flag = False
                headers = HEADERS_STARRAIL_STATUS_WIDGET.copy()
                url = f"{URL_STARRAIL_NOTE_WIDGET}"
                async for attempt in get_async_retry(False):
                    with attempt:
                        headers["DS"] = generate_ds(data={})
                        async with httpx.AsyncClient() as client:
                            cookies = account.cookies.to_dict(v2_stoken=True, cookie_type=True)
                            res = await client.get(url, headers=headers,
                                                   cookies=cookies,
                                                   timeout=plugin_config.preference.timeout)
                        api_result = ApiResultHandler(res.json())
                        if api_result.login_expired:
                            logger.info(
                                f"崩铁实时便笺: 用户 {account.display_name} 登录失效")
                            logger.debug(f"网络请求返回: {res.text}")
                            return StarRailNoteStatus(login_expired=True), None

                        if api_result.invalid_ds:
                            logger.info(
                                f"崩铁实时便笺: 用户 {account.display_name} DS 校验失败")
                            logger.debug(f"网络请求返回: {res.text}")
                        if api_result.retcode == 1034:
                            logger.info(
                                f"崩铁实时便笺: 用户 {account.display_name} 可能被验证码阻拦")
                            logger.debug(f"网络请求返回: {res.text}")
                        return StarRailNoteStatus(success=True), type_validate_python(StarRailNote, api_result.data)
            except tenacity.RetryError as e:
                if is_incorrect_return(e):
                    logger.exception("崩铁实时便笺: 服务器没有正确返回")
                    logger.debug(f"网络请求返回: {res.text}")
                    return StarRailNoteStatus(incorrect_return=True), None
                else:
                    logger.exception("崩铁实时便笺: 请求失败")
                    return StarRailNoteStatus(network_error=True), None
    if flag:
        return StarRailNoteStatus(no_starrail_account=True), None


async def create_verification(
        account: UserAccount = None,
        retry: bool = True
) -> Tuple[BaseApiStatus, Optional[MmtData]]:
    """
    创建人机验证任务 - 一般用于米游社讨论区签到

    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    headers = HEADERS_BBS_VERIFICATION.copy()
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                device_id = account.device_id_android if account else generate_device_id()
                headers["x-rpc-device_id"] = device_id
                headers["x-rpc-device_fp"] = account.device_fp if account and account.device_fp else \
                    generate_fp_locally()
                headers["DS"] = generate_ds(salt=plugin_env.salt_config.SALT_BBS)
                async with httpx.AsyncClient() as client:
                    res = await client.get(
                        URL_CREATE_VERIFICATION,
                        headers=headers,
                        cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                return BaseApiStatus(success=True), type_validate_python(MmtData, api_result.data)
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("创建人机验证任务(create_verification) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("创建人机验证任务(create_verification) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def verify_verification(
        mmt_data: MmtData,
        geetest_result: GeetestResult,
        account: UserAccount = None,
        retry: bool = True
) -> BaseApiStatus:
    """
    提交人机验证结果 - 一般用于米游社讨论区签到

    :param mmt_data: 极验验证任务数据
    :param geetest_result: 极验验证结果
    :param account: 用户账户数据
    :param retry: 是否允许重试
    """
    headers = HEADERS_BBS_VERIFICATION.copy()
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                content = {
                    "geetest_seccode": geetest_result.seccode,
                    "geetest_challenge": mmt_data.challenge,
                    "geetest_validate": geetest_result.validate,
                }
                device_id = account.device_id_android if account else generate_device_id()
                headers["x-rpc-device_id"] = device_id
                headers["x-rpc-device_fp"] = account.device_fp if account and account.device_fp else \
                    generate_fp_locally()
                headers["DS"] = generate_ds(salt=plugin_env.salt_config.SALT_BBS)
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_VERIFY_VERIFICATION,
                        headers=headers,
                        cookies=account.cookies.to_dict(v2_stoken=True, cookie_type=True),
                        json=content,
                        timeout=plugin_config.preference.timeout)
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    return BaseApiStatus(success=True)
                else:
                    return BaseApiStatus()
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("验证人机验证结果(verify_verification) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True)
        else:
            logger.exception("验证人机验证结果(verify_verification) - 请求失败")
            return BaseApiStatus(network_error=True)


async def fetch_game_token_qrcode(
        device_id: str,
        app_id: str,
        retry: bool = True
) -> Tuple[BaseApiStatus, Optional[Tuple[str, str]]]:
    """
    获取米游社扫码登录（GameToken）二维码

    :param device_id: 设备ID
    :param app_id: 登录的应用标识符
    :param retry: 是否允许重试
    :return 其中 ``Tuple[str, str]`` 为二维码URL和用于查询二维码扫描状态的 ``token``
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                content = {
                    "app_id": app_id,
                    "device": device_id,
                }
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_FETCH_GAME_TOKEN_QRCODE,
                        json=content,
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    qrcode_url = api_result.data["url"]
                    url = urlparse(qrcode_url)
                    return BaseApiStatus(success=True), (qrcode_url, parse_qs(url.query)["ticket"][0])
                else:
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取米游社扫码登录(fetch_game_token_qrcode) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("获取米游社扫码登录(fetch_game_token_qrcode) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def query_game_token_qrcode(
        ticket: str,
        device_id: str,
        app_id: str = "1",
        retry: bool = True
) -> Tuple[QueryGameTokenQrCodeStatus, Optional[Tuple[str, str]]]:
    """
    查询米游社扫码登录（GameToken）二维码扫描状态

    :param ticket: 生成二维码时返回的 URL 参数中 ``ticket`` 字段的值
    :param device_id: 设备ID
    :param app_id: 登录的应用标识符
    :param retry: 是否允许重试
    :return 其中 ``Tuple[str, str]`` 为米游社账号ID和 GameToken
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                content = {
                    "app_id": app_id,
                    "device": device_id,
                    "ticket": ticket
                }
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_QUERY_GAME_TOKEN_QRCODE,
                        json=content,
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    if api_result.data["stat"] == "Init":
                        return QueryGameTokenQrCodeStatus(qrcode_init=True), None
                    elif api_result.data["stat"] == "Scanned":
                        return QueryGameTokenQrCodeStatus(qrcode_scanned=True), None
                    else:
                        payload_raw = api_result.data["payload"]["raw"]
                        parsed_payload: Dict[str, str] = json.loads(payload_raw)
                        return QueryGameTokenQrCodeStatus(success=True), (
                            parsed_payload["uid"],
                            parsed_payload["token"]
                        )
                elif api_result.retcode == -106:
                    return QueryGameTokenQrCodeStatus(qrcode_expired=True), None
                else:
                    return QueryGameTokenQrCodeStatus(), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("查询米游社扫码登录(query_game_token_qrcode) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return QueryGameTokenQrCodeStatus(incorrect_return=True), None
        else:
            logger.exception("查询米游社扫码登录(query_game_token_qrcode) - 请求失败")
            return QueryGameTokenQrCodeStatus(network_error=True), None


async def get_token_by_game_token(
        bbs_uid: str,
        game_token: str,
        retry: bool = True
) -> Tuple[BaseApiStatus, Optional[BBSCookies]]:
    """
    通过 GameToken 获取 STokenV2 和 mid

    :param bbs_uid: 米游社账号 UID
    :param game_token: 有效的 GameToken
    :param retry: 是否允许重试
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                content = {
                    "account_id": int(bbs_uid),
                    "game_token": game_token
                }
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_GET_TOKEN_BY_GAME_TOKEN,
                        headers={"x-rpc-app_id": "bll8iq97cem8"},
                        json=content,
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    stoken_v2 = api_result.data["token"]["token"]
                    mid = api_result.data["user_info"]["mid"]
                    return BaseApiStatus(success=True), BBSCookies(stoken_v2=stoken_v2, mid=mid)
                else:
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("通过 GameToken 获取 SToken(get_token_by_game_token) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("通过 GameToken 获取 SToken(get_token_by_game_token) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def get_cookie_token_by_game_token(
        bbs_uid: str,
        game_token: str,
        retry: bool = True
) -> Tuple[BaseApiStatus, Optional[BBSCookies]]:
    """
    通过 GameToken 获取 CookieToken

    :param bbs_uid: 米游社账号 UID
    :param game_token: 有效的 GameToken
    :param retry: 是否允许重试
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                content = {
                    "account_id": int(bbs_uid),
                    "game_token": game_token
                }
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_GET_COOKIE_TOKEN_BY_GAME_TOKEN,
                        headers={"x-rpc-app_id": "bll8iq97cem8"},
                        json=content,
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    cookie_token = api_result.data["token"]["token"]
                    return BaseApiStatus(success=True), BBSCookies(cookie_token=cookie_token)
                else:
                    logger.debug(f"网络请求返回: {res.text}")
                    return BaseApiStatus(), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("通过 GameToken 获取 CookieToken(get_cookie_token_by_game_token) - 服务器没有正确返回")
            logger.debug(f"网络请求返回: {res.text}")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("通过 GameToken 获取 CookieToken(get_cookie_token_by_game_token) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def fetch_hyp_qrcode(retry: bool = True) -> Tuple[BaseApiStatus, Optional[Tuple[str, str, str]]]:
    """
    获取米游社扫码登录二维码（米哈游启动器 HYP 扫码，替代已无法使用的 hk4e-sdk GameToken 扫码）

    :param retry: 是否允许重试
    :return: 成功时返回 ``(二维码URL, ticket, device_id)``，查询扫码状态时需要原样传回 ticket 和 device_id
    """
    device_id = uuid.uuid4().hex + uuid.uuid4().hex
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_HYP_CREATE_QRCODE,
                        content=json_body({}),
                        headers=_hyp_headers(device_id),
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode == 0:
                    return BaseApiStatus(success=True), (api_result.data["url"], api_result.data["ticket"], device_id)
                logger.warning(f"获取米游社扫码登录二维码失败: retcode={api_result.retcode} "
                               f"message={api_result.message}")
                return BaseApiStatus(), None
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("获取米游社扫码登录二维码(fetch_hyp_qrcode) - 服务器没有正确返回")
            return BaseApiStatus(incorrect_return=True), None
        else:
            logger.exception("获取米游社扫码登录二维码(fetch_hyp_qrcode) - 请求失败")
            return BaseApiStatus(network_error=True), None


async def query_hyp_qrcode(
        ticket: str,
        device_id: str,
        retry: bool = True
) -> Tuple[QueryGameTokenQrCodeStatus, Optional[BBSCookies]]:
    """
    查询米游社扫码登录（HYP）二维码状态

    :param ticket: ``fetch_hyp_qrcode`` 返回的 ticket
    :param device_id: ``fetch_hyp_qrcode`` 返回的 device_id
    :param retry: 是否允许重试
    :return: 确认登录后返回包含 bbs_uid、stoken_v2（启动器作用域）和 mid 的 BBSCookies
    """
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_HYP_QUERY_QRCODE,
                        content=json_body({"ticket": ticket}),
                        headers=_hyp_headers(device_id),
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                if api_result.retcode != 0:
                    # 二维码过期、被取消等情况都会返回非 0 的 retcode
                    logger.info(f"米游社扫码登录二维码已失效: retcode={api_result.retcode} "
                                f"message={api_result.message}")
                    return QueryGameTokenQrCodeStatus(qrcode_expired=True), None
                stat = api_result.data.get("status")
                if stat == "Created":
                    return QueryGameTokenQrCodeStatus(qrcode_init=True), None
                if stat == "Scanned":
                    return QueryGameTokenQrCodeStatus(qrcode_scanned=True), None
                if stat != "Confirmed":
                    logger.warning(f"米游社扫码登录二维码状态未知: {stat}")
                    return QueryGameTokenQrCodeStatus(incorrect_return=True), None

                tokens: List[Dict[str, Any]] = api_result.data.get("tokens") or []
                user_info: Dict[str, Any] = api_result.data.get("user_info") or {}
                stoken = next((t.get("token") for t in tokens if t.get("token_type") == EXCHANGE_TOKEN_TYPE_STOKEN
                               or t.get("name") in ("stoken", "stoken_v2")), None)
                if not stoken and tokens:
                    stoken = tokens[0].get("token")
                aid = str(user_info.get("aid") or user_info.get("uid") or "")
                mid = str(user_info.get("mid") or "")
                if not stoken or not aid or not mid:
                    logger.warning("米游社扫码登录已确认，但返回中缺少 stoken / aid / mid")
                    return QueryGameTokenQrCodeStatus(incorrect_return=True), None
                cookies = BBSCookies(stoken=stoken, mid=mid)
                cookies.bbs_uid = aid
                return QueryGameTokenQrCodeStatus(success=True), cookies
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception("查询米游社扫码登录(query_hyp_qrcode) - 服务器没有正确返回")
            return QueryGameTokenQrCodeStatus(incorrect_return=True), None
        else:
            logger.exception("查询米游社扫码登录(query_hyp_qrcode) - 请求失败")
            return QueryGameTokenQrCodeStatus(network_error=True), None


async def get_bbs_stoken_by_hyp_stoken(
        cookies: BBSCookies,
        device_id: str,
        device_fp: Optional[str] = None,
        retry: bool = True
) -> Tuple[GetCookieStatus, Optional[BBSCookies]]:
    """
    把 HYP 扫码得到的启动器作用域 stoken 换成米游社 App 作用域的 stoken

    启动器作用域的 stoken 会被米游社讨论区签到等接口拒绝（-100），需要先用它创建 AuthTicket，再以米游社 App 身份登录。

    :param cookies: ``query_hyp_qrcode`` 返回的 BBSCookies，需要包含 bbs_uid、stoken_v2 和 mid
    :param device_id: 扫码时使用的 device_id
    :param device_fp: X_RPC_DEVICE_FP
    :param retry: 是否允许重试
    :return: 成功时返回包含 bbs_uid、米游社 App stoken_v2 和 mid 的新 BBSCookies
    """
    if not cookies.stoken_v2:
        return GetCookieStatus(missing_stoken_v2=True), None
    if not cookies.mid:
        return GetCookieStatus(missing_mid=True), None
    if not (cookies.bbs_uid or "").isdigit():
        return GetCookieStatus(missing_bbs_uid=True), None
    device_fp = device_fp or generate_fp_locally()
    step = "创建 AuthTicket"
    try:
        async for attempt in get_async_retry(retry):
            with attempt:
                step = "创建 AuthTicket"
                ticket_body = json_body({
                    "game_biz": "bbs_cn",
                    "stoken": cookies.stoken_v2,
                    "uid": int(cookies.bbs_uid),
                    "mid": cookies.mid,
                })
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        URL_CREATE_AUTH_TICKET,
                        content=ticket_body,
                        headers=_hyp_headers(device_id, device_fp),
                        timeout=plugin_config.preference.timeout
                    )
                    api_result = ApiResultHandler(res.json())
                    ticket = (api_result.data or {}).get("ticket") if api_result.retcode == 0 else None
                    if not ticket:
                        logger.warning(f"换取米游社 App stoken - {step} 失败: retcode={api_result.retcode} "
                                       f"message={api_result.message}")
                        if api_result.login_expired:
                            return GetCookieStatus(login_expired=True), None
                        return GetCookieStatus(incorrect_return=True), None

                    step = "AuthTicket 登录"
                    login_body = json_body({"ticket": ticket})
                    res = await client.post(
                        URL_LOGIN_BY_AUTH_TICKET,
                        content=login_body,
                        headers=_passport_app_headers(login_body, device_id, device_fp),
                        timeout=plugin_config.preference.timeout
                    )
                api_result = ApiResultHandler(res.json())
                token, aid, mid = _parse_passport_token(api_result) if api_result.retcode == 0 else ("", "", "")
                if not token:
                    logger.warning(f"换取米游社 App stoken - {step} 失败: retcode={api_result.retcode} "
                                   f"message={api_result.message}")
                    if api_result.login_expired:
                        return GetCookieStatus(login_expired=True), None
                    return GetCookieStatus(incorrect_return=True), None
                new_cookies = BBSCookies(stoken=token, mid=mid or cookies.mid)
                new_cookies.bbs_uid = aid or cookies.bbs_uid
                return GetCookieStatus(success=True), new_cookies
    except tenacity.RetryError as e:
        if is_incorrect_return(e):
            logger.exception(f"换取米游社 App stoken - {step}: 服务器没有正确返回")
            return GetCookieStatus(incorrect_return=True), None
        else:
            logger.exception(f"换取米游社 App stoken - {step}: 网络请求失败")
            return GetCookieStatus(network_error=True), None
