from io import BytesIO
from pathlib import Path
import json

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt


BASE = Path(__file__).resolve().parent
DOCS = BASE.parent
OUTPUT = DOCS / "copilot-sandbox-feature-overview-user-journey.pptx"
SOURCE = Path.home() / "AppData/Roaming/Code/User/workspaceStorage/vscode-chat-images"
FONT = "Microsoft YaHei"
INK = "182C28"
MUTED = "536760"
GREEN = "197448"
TEAL = "087F8C"
LIGHT = "EEF5F0"
WHITE = "FFFFFF"
ORANGE = "A95222"
DECK = Presentation()
DECK.slide_width = Inches(13.333333)
DECK.slide_height = Inches(7.5)
TEXT_BOXES = []


def color(value):
    return RGBColor.from_string(value)


def rect(slide, left, top, width, height, fill, line=None):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color(fill)
    shape.line.fill.background()
    if line:
        shape.line.color.rgb = color(line)
    return shape


def text(slide, content, left, top, width, height, size=20, fill=INK, bold=False):
    shape = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height)
    )
    frame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    for index, line in enumerate(content.split("\n")):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = line
        paragraph.font.name = FONT
        paragraph.font.size = Pt(size)
        paragraph.font.bold = bold
        paragraph.font.color.rgb = color(fill)
        paragraph.space_after = Pt(8)
        paragraph.line_spacing = 1.18
    TEXT_BOXES.append((len(DECK.slides), shape))
    return shape


def slide(title, eyebrow, subtitle=None):
    result = DECK.slides.add_slide(DECK.slide_layouts[6])
    result.background.fill.solid()
    result.background.fill.fore_color.rgb = color(WHITE)
    rect(result, 0, 0, 0.15, 7.5, GREEN)
    text(result, eyebrow, 0.55, 0.3, 11.5, 0.3, 11, GREEN, True)
    text(result, title, 0.55, 0.82, 12.2, 0.65, 30, bold=True)
    if subtitle:
        text(result, subtitle, 0.58, 1.58, 12.0, 0.6, 17, MUTED)
    rect(result, 0.55, 7.03, 12.2, 0.012, "D8E3DD")
    text(result, "COPILOT SANDBOX  /  用户功能介绍", 0.58, 7.15, 10.2, 0.22, 10, MUTED)
    text(result, f"{len(DECK.slides):02d}", 12.22, 7.12, 0.5, 0.27, 11, GREEN, True)
    return result


def item(target, title, body, left, top, width, accent=GREEN):
    text(target, title, left, top, width, 0.4, 20, accent, True)
    text(target, body, left, top + 0.55, width, 1.1, 17, MUTED)


def note(target, content):
    target.notes_slide.notes_text_frame.text = content


def screenshot(path, crop=None, masks=()):
    image = Image.open(path).convert("RGB")
    width, height = image.size
    draw = ImageDraw.Draw(image)
    for bounds, fill in masks:
        draw.rectangle(
            tuple(int(value * (width if index % 2 == 0 else height))
                  for index, value in enumerate(bounds)),
            fill=fill,
        )
    if crop:
        image = image.crop(tuple(
            int(value * (width if index % 2 == 0 else height))
            for index, value in enumerate(crop)
        ))
    data = BytesIO()
    image.save(data, format="PNG")
    data.seek(0)
    return data, image.size


def picture(target, prepared, left, top, width, height):
    stream, dimensions = prepared
    ratio = min(width / dimensions[0], height / dimensions[1])
    actual_width, actual_height = dimensions[0] * ratio, dimensions[1] * ratio
    stream.seek(0)
    target.shapes.add_picture(
        stream,
        Inches(left + (width - actual_width) / 2),
        Inches(top + (height - actual_height) / 2),
        width=Inches(actual_width), height=Inches(actual_height),
    )


def prepare_images():
    application = screenshot(
        SOURCE / "image-1796951666774.png", (0.20, 0.38, 0.965, 0.985)
    )
    Image.open(application[0]).save(BASE / "feature-overview-application.png")
    return {
        "application": application,
        "keepalive": screenshot(
            SOURCE / "image-1796949036255.png", (0.21, 0.115, 0.995, 0.445)
        ),
        "binding": screenshot(
            SOURCE / "image-1796949064132.png", (0.367, 0.0, 0.99, 0.60),
            [((0.38, 0.075, 0.93, 0.11), "#E2E9E4")],
        ),
        "pat": screenshot(
            SOURCE / "image-1796949103090.png", (0.327, 0.123, 0.732, 0.987),
            [((0.341, 0.18, 0.70, 0.214), "#E2E9E4"),
             ((0.341, 0.237, 0.70, 0.266), "#E2E9E4"),
             ((0.341, 0.453, 0.714, 0.534), "#E2E9E4")],
        ),
        "operations": screenshot(
            SOURCE / "image-1796949535002.png", (0.247, 0.09, 0.90, 0.90)
        ),
        "environments": screenshot(
            BASE / "feature-overview-vscode-environments.png", (0.035, 0.29, 0.475, 0.995),
            [((0.06, 0.515, 0.47, 0.802), "#303735")],
        ),
        "session": screenshot(
            BASE / "feature-overview-vscode-session.png", (0.23, 0.105, 0.998, 0.998),
            [((0.295, 0.712, 0.86, 0.755), "#303735"),
             ((0.65, 0.85, 0.998, 0.89), "#303735")],
        ),
        "wechat": screenshot(
            BASE / "feature-overview-wechat-conversation.png", (0.0, 0.43, 1.0, 0.89),
            [((0.055, 0.541, 0.85, 0.607), "#D5DDD8"),
               ((0.035, 0.834, 0.66, 0.885), "#D5DDD8")],
        ),
    }


def build():
    images = prepare_images()
    target = slide("Copilot Sandbox", "REMOTE AGENT / ON DEMAND", "远端运行 Agent，本地与微信按需接入")
    text(target, "让 AI Agent 在受控环境执行，\n让用户专注任务与结果。", 0.65, 2.45, 11.6, 1.4, 32, bold=True)
    for left, title, body in [
        (0.65, "远程与按需", "云端执行，空闲暂停；\n需要时恢复使用。"),
        (4.85, "隔离与控制", "收敛权限与出站访问，\n降低对本机的影响。"),
        (9.0, "本地互联", "Web 准备环境，\n客户端发起任务。"),
    ]:
        rect(target, left, 4.42, 3.65, 0.04, GREEN)
        item(target, title, body, left, 4.7, 3.65)
    note(target, "依据已确认 Markdown。安全效果取决于实际隔离、权限及网络配置，不构成生产级安全承诺。客户端包括受支持的 VS Code、Copilot CLI 和微信Claw。")

    target = slide("第一步：申请并激活 Copilot Sandbox", "START HERE / APPLY & ACTIVATE", "从“我的申请”开始，选择 Copilot Sandbox，填写用途并提交。")
    item(target, "01  在线申请", "GitHub 登录后提交申请，\n在平台查看审批进度。", 0.65, 2.45, 4.0)
    item(target, "02  批准后激活", "提交本人 Copilot PAT，\n跟踪创建与初始化结果。", 0.65, 4.05, 4.0, TEAL)
    picture(target, images["application"], 4.95, 2.3, 7.7, 3.85)
    text(target, "申请页面：选择环境类型、填写用途、提交申请。", 5.0, 6.25, 7.6, 0.4, 13, MUTED)
    note(target, "申请截图已裁去个人欢迎语、管理员入口与手绘标记。VS Code Sandbox 卡片为即将支持，不代表不能通过 VS Code 客户端使用已激活的 Copilot Sandbox。批准不会创建资源；申请人需随后激活。申请支持查看进度与撤回待审批记录。客户端应使用与激活一致的 GitHub 账号。")

    target = slide("在 VS Code 中连接并使用远端 Copilot", "CLIENT 01 / VS CODE", "登录同一 GitHub 账号 → 连接远端 Environment → 选择项目并发送任务")
    picture(target, images["environments"], 0.65, 2.55, 3.3, 3.5)
    picture(target, images["session"], 4.35, 2.25, 8.3, 4.25)
    text(target, "入口示意：GitHub Environments\n图中尚未切换到 Sandbox", 0.65, 6.12, 3.5, 0.62, 12, MUTED)
    text(target, "远端会话与终端示例；先核对环境与工作目录，再执行任务。", 4.4, 6.57, 8.1, 0.35, 12, MUTED)
    note(target, "打开 Agents window，通过远程环境管理连接目标；在 Environment 中选择目标，而不是 This Computer。选择 Sandbox 内项目，本地文件不会自动上传。入口依赖客户端版本、账号开通及组织策略。第一张入口图并未选择远端实例，不能作为已连接证明；第二张由用户提供，未独立复验。账号、设备名称和环境标识已遮盖。")

    target = slide("微信扫码绑定，全程 Web 操作", "CONNECT / WECHAT BINDING", "在“我的 Sandbox”打开“维护微信Claw”，无需手动进入环境配置绑定。")
    item(target, "准备运行环境", "平台在目标 Sandbox 中准备接入。", 0.65, 2.45, 4.4)
    item(target, "扫码并确认", "页面获取二维码，在微信内确认登录。", 0.65, 3.95, 4.4)
    text(target, "绑定成功后，去微信发送消息并核对回复。", 0.65, 5.65, 4.35, 0.9, 19, GREEN, True)
    picture(target, images["binding"], 5.45, 2.35, 7.2, 3.85)
    text(target, "绑定成功表示登录已确认，不等于收发已验证。", 5.6, 6.35, 7.0, 0.35, 13, MUTED)
    note(target, "关闭弹窗不取消已受理任务，关闭网页不会结束独立 bridge 进程。移除平台记录不停止远端进程或撤销微信访问。真实暂停恢复后的进程、认证和续聊仍需验证。截图中的名称已遮盖。")

    target = slide("在微信中发起请求、查看 Copilot 回复", "CLIENT 02 / WECHAT", "Web 完成绑定后，在对应 Claw 对话中继续使用远端环境。")
    item(target, "先确认环境可用", "目标 Sandbox 正在运行，\n微信扫码登录已确认。", 0.65, 2.55, 6.0)
    item(target, "再验证一次实际交互", "发送只读请求，核对返回结果，\n再继续任务或追问。", 0.65, 4.05, 6.0, TEAL)
    text(target, "使用同一底层环境，\n不代表自动共享同一会话上下文。", 0.65, 5.8, 6.1, 0.85, 18, MUTED)
    picture(target, images["wechat"], 8.1, 2.05, 4.3, 4.7)
    note(target, "用户提供的 Claw 对话截图，仅作交互界面展示。已遮盖位置推断、私人对话与暗号。截图不单独证明消息来源与底层 Sandbox 的对应关系，不作为通用语音能力或 Memory 暂停恢复的验收证据。")

    target = slide("每个 Sandbox，都有清晰的日常操作", "DAILY OPERATIONS", "按环境当前状态显示可用操作；停止、恢复和状态查询各司其职。")
    picture(target, images["operations"], 0.8, 2.25, 11.7, 1.7)
    for left, title, body in [
        (0.65, "刷新状态 / 恢复", "刷新只查询，不唤醒。\n恢复后等待运行，再重新连接。"),
        (4.85, "停止 / 确认已连接", "不用时主动停止环境。\n连接确认不是连通性检测。"),
        (9.0, "详情 / 接入维护", "展开详情，查看进度与 ID。\n按需维护微信或更新 PAT。"),
    ]:
        item(target, title, body, left, 4.55, 3.65)
    note(target, "截图仅截取资源状态与操作区，已裁去原环境名称。恢复适用于已暂停或停止的目标；暂停目标不会被客户端或微信消息自动唤醒。操作可能产生费用。")

    target = slide("PAT 在线续期，保留原工作环境", "MAINTAIN / PAT RENEWAL", "凭据到期或轮换时，在“我的 Sandbox”点击“更新 PAT”。")
    item(target, "不重建环境", "保留 Sandbox ID、文件与 Memory 暂停策略。", 0.65, 2.55, 6.1)
    item(target, "旧 PAT 过期，仍可提交更新", "使用同一 GitHub 账号的新细粒度 PAT，\n并授予 Copilot Requests 权限。", 0.65, 4.02, 6.1, TEAL)
    text(target, "凭据更新与模型列表检查分开展示；\n现有客户端会话仍需实际验证。", 0.65, 5.75, 6.1, 0.85, 18, MUTED)
    picture(target, images["pat"], 8.15, 1.95, 4.15, 4.85)
    note(target, "新 PAT 仅在网页凭据输入框中填写，不发到聊天、Issue 或配置文件。平台尚不自动核验 GitHub 账号一致性。停止目标可能为模型列表检查而恢复并产生费用；不默认重启，关闭弹窗不取消任务。截图中的账号与资源信息已遮盖。")

    target = slide("使用前，记住这三点", "READY TO USE", "按需运行、按需恢复；以实际连接和结果确认可用。")
    for top, number, title, body in [
        (2.5, "01", "账号与权限", "使用有效的 Copilot 权限；PAT 激活与客户端使用同一 GitHub 账号。"),
        (3.85, "02", "暂停与恢复", "长时间无活动默认 30 分钟暂停；再次使用先到平台点击“恢复”。"),
        (5.2, "03", "费用与可用范围", "运行、恢复及微信后台活动可能产生费用；功能以所在环境已启用为准。"),
    ]:
        text(target, number, 0.65, top, 0.8, 0.5, 28, GREEN, True)
        text(target, title, 1.75, top, 3.2, 0.45, 22, bold=True)
        text(target, body, 5.0, top, 7.4, 0.85, 18, MUTED)
    note(target, "本演示依据用户确认的功能文稿与提供截图编制，侧重用户体验。不替代独立技术验证、真实环境验收或生产可用性承诺。Issue 跟踪未授权，未执行远程登记或同步。")

    target = slide("条件保活，降低工作期间暂停风险", "BACKGROUND SUPPORT / KEEPALIVE", "检测到符合规则的 Copilot 出站活动后，向运行中的 Sandbox 派发保活命令。")
    item(target, "有活动，按规则保活", "启用后自动纳入符合条件的环境，\n不需要用户手动维持活动。", 0.65, 2.55, 4.5)
    item(target, "无活动，默认 30 分钟暂停", "包括没有 Copilot 或微信触发的活动。\n继续使用时，在平台点击“恢复”。", 0.65, 4.4, 4.5, TEAL)
    picture(target, images["keepalive"], 5.5, 2.6, 7.15, 3.3)
    text(target, "匹配规则界面节选", 5.7, 6.0, 6.8, 0.3, 12, MUTED)
    note(target, "保活依据网络活动判断，不等于识别所有 Agent 工作状态。可靠 allowed 命中才具备派发资格；命令成功不证明 ACA 已计入 Active。不会自动恢复已暂停目标，不能承诺绝不 Suspend。")

    target = slide("统一使用体验，拓展更多可能", "VALUE & POSSIBILITIES", "从 Copilot + ACA Sandbox 出发，以松耦合思路拓展 Agent 与执行环境。")
    for left, title, current, possibilities, accent in [
        (0.65, "Agent / Harness", "当前：Copilot CLI", "拓展方向：Codex、Claude Code 等", GREEN),
        (6.95, "执行环境", "当前：ACA Sandbox", "拓展方向：VM、容器等", TEAL),
    ]:
        rect(target, left, 2.5, 5.7, 0.045, accent)
        text(target, title, left, 2.75, 5.7, 0.45, 22, accent, True)
        text(target, current, left, 3.45, 5.7, 0.45, 23, bold=True)
        text(target, possibilities, left, 4.1, 5.7, 0.5, 18, MUTED)
    rect(target, 0.65, 5.05, 12.0, 0.65, LIGHT)
    text(target, "统一申请与接入体验  ·  按需运行  ·  受控执行  ·  本地与远端协作", 0.9, 5.21, 11.5, 0.38, 18, GREEN, True)
    text(target, "让 Agent 的选择，不再绑定单一基础设施。", 0.65, 6.03, 12.0, 0.5, 26, bold=True)
    text(target, "其他组合是可适配的演进方向，需完成接口、认证、生命周期与安全验证，并非当前即插即用能力。", 0.65, 6.65, 12.0, 0.28, 12, MUTED)
    note(target, "本页为用户要求的价值总结与拓展愿景。Agent Harness 和执行环境在职责上可解耦，但当前实现仍包含 Copilot 认证、host/ACP 协议和 Azure 资源操作等专用路径。Codex、Claude Code、VM、容器均是后续适配方向，不宣称已完成接入、通用插件化、兼容性或安全验收。更换基础设施后不能直接沿用 ACA Memory 暂停或条件保活语义。")

    DECK.core_properties.title = "Copilot Sandbox：用户功能介绍"
    DECK.core_properties.subject = "从平台申请激活到 VS Code 与微信使用"
    DECK.core_properties.author = ""
    DECK.core_properties.keywords = "Copilot, Sandbox, 条件保活, 微信Claw, PAT"
    DECK.save(OUTPUT)
    reopened = Presentation(OUTPUT)
    assert len(reopened.slides) == 10
    image_count = sum(shape.shape_type == 13 for entry in reopened.slides for shape in entry.shapes)
    assert image_count == 8, image_count
    titles = [entry.shapes[2].text for entry in reopened.slides]
    assert titles[1] == "第一步：申请并激活 Copilot Sandbox", titles
    assert titles[-2] == "条件保活，降低工作期间暂停风险", titles
    assert titles[-1] == "统一使用体验，拓展更多可能", titles
    for number, shape in TEXT_BOXES:
        assert shape.left >= 0 and shape.top >= 0, (number, shape.text)
        assert shape.left + shape.width <= DECK.slide_width, (number, shape.text)
        assert shape.top + shape.height <= DECK.slide_height, (number, shape.text)
    print(json.dumps({"output": str(OUTPUT), "slides": len(reopened.slides),
                      "embedded_images": image_count, "text_bounds": "passed",
                      "bytes": OUTPUT.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    build()