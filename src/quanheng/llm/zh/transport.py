"""Copy about reaching the language model at all: settings, the request, what went wrong."""

NOT_CONFIGURED = "还没有配置语言模型。到“设置”里配置，或者不用它：所有计算都不需要语言模型。"
NOT_CONFIGURED_BECAUSE = "语言模型的配置用不了：{problem} 到“设置”里改，或者不用它。"
ENV_MANAGED = (
    "语言模型的设置由环境变量 QUANHENG_LLM_BASE_URL 等决定，不能在这里改。"
    "要改，改环境变量之后重新启动。"
)

UNREACHABLE = {
    "dns": "连不上语言模型的服务：找不到这个地址。检查服务地址有没有写错、网络通不通。",
    "refused": "连不上语言模型的服务：对方没有在这个地址和端口上接受连接。",
    "tls": (
        "连不上语言模型的服务：证书校验没有通过。"
        "如果地址没有写错，可能是这台电脑上的 Python 找不到系统的根证书，"
        "可以用环境变量 SSL_CERT_FILE 指给它。"
    ),
    "timeout": (
        "语言模型的服务没有在限定的时间内答完，已经放弃这一次。可以再试，或者换一个更快的模型。"
    ),
    "redirect": (
        "语言模型的服务把请求转到了别的地址，权衡没有跟过去。把服务地址改成最终的那个地址。"
    ),
    "not_local": "服务地址用的是 http，但连上的不是这台电脑。http 只能用于本机。",
    "other": "连不上语言模型的服务。检查服务地址和网络。",
}

REFUSED = "语言模型的服务拒绝了这次请求（HTTP {status}）。{hint}"
REFUSED_HINTS = {
    401: "多半是密钥不对。",
    403: "多半是密钥没有这个权限。",
    404: "多半是服务地址或模型名不对。",
    429: "对方说请求太频繁，或者额度用完了。",
}
REFUSED_HINT_SERVER = "是对方的服务出了问题，过一会儿再试。"
REFUSED_HINT_OTHER = "检查服务地址、模型名和密钥。"

BAD_ANSWER = (
    "语言模型的服务答了，但不是预期的样子（{what}）。这个地址可能不是 OpenAI 兼容的对话接口。"
)
BAD_ANSWER_NOT_JSON = "回答不是 JSON"
BAD_ANSWER_NO_CONTENT = "回答里没有文字内容"
BAD_ANSWER_TOO_LARGE = "回答太大"

OUTPUT_REJECTED = "语言模型的回答没有通过检查，已经丢弃。"
# R1、R2：回答的外形，四个功能共用。
REJECTED_NO_OBJECT = "回答里找不到一个 JSON 对象"
REJECTED_BAD_JSON = "回答里的 JSON 不合规（有重复的键，或者有 NaN、Infinity）"
REJECTED_TOO_LONG = "回答太长"
