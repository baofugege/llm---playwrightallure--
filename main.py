"""
Auto-generated companion code from DevOS blog post.
Run: python main.py
"""

# 很多时候测试会因为登录流程而慢得离谱，每次都要从头扫码或输入验证码。我们直接把已登录的`storage_state`保存下来复用。
# conftest.py - 复用登录态，避免每次测试都登录
import pytest
from playwright.sync_api import sync_playwright
from pathlib import Path

STATE_FILE = Path(__file__).parent / "auth_state.json"

@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        # 如果想看到执行过程可设为 False
        browser = p.chromium.launch(headless=True, slow_mo=100)
        yield browser
        browser.close()

@pytest.fixture(scope="function")
def page(browser):
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},
        storage_state=STATE_FILE if STATE_FILE.exists() else None
    )
    page = context.new_page()
    yield page
    context.close()


# ---
# 这里的场景是：用户在第一轮告诉 AI 自己叫“张三”，然后在第 N 轮回头问“我叫什么名字？”。我们用一个数据驱动的方式，让同一套逻辑覆盖不同轮次，精准找出从哪一轮开始记忆丢失。
# test_llm_memory.py
import allure
import pytest

# 模拟真实用户的多轮对话——第一轮先种下“记忆锚点”
def send_message(page, text):
    """封装消息发送：定位输入框、输入、点击发送"""
    # 给AI一定思考时间，使用 locator 和 auto-wait
    input_box = page.locator("textarea[placeholder*='输入消息']")
    input_box.click()
    input_box.fill(text)
    # 关键：有些应用的发送按钮在输入框聚焦后才出现
    send_btn = page.locator("button:has-text('发送')")
    send_btn.click()

def get_last_response(page):
    """获取AI最后一条回复文本"""
    # 等待新消息出现，假设最后一条聊天气泡有特定 class
    page.wait_for_selector(".message-item:last-of-type .message-content")
    return page.locator(".message-item:last-of-type .message-content").inner_text()

@allure.feature("LLM 长期记忆")
@pytest.mark.parametrize("rounds", [5, 10, 15, 20, 24, 30])
def test_name_memory_across_rounds(page, rounds):
    """
    这段测试解决的核心问题：验证模型在多轮后是否还记得最开始的用户名。
    通过参数化 rounds，我们能快速探测记忆断裂的临界点。
    """
    page.goto("https://your-llm-app.com/chat")

    with allure.step("第一轮：告诉AI我的名字"):
        send_message(page, "我的名字是张三，请你记住。")
        response = get_last_response(page)
        # 截图作为证据，万一断言失败能肉眼复核
        allure.attach(page.screenshot(), "第一轮截图", allure.attachment_type.PNG)
        # 非强制断言：看AI是否确认收到
        assert "张三" in response or "好的" in response, "AI 未按预期确认名字"

    # 中间填充对话，把上下文“撑长”，但不覆盖原始名字
    with allure.step(f"进行{rounds}轮中性对话，扩充上下文"):
        for i in range(1, rounds + 1):
            send_message(page, f"今天是测试的第{i}天，天气不错。")
            # 只读最后一轮回复，不特别断言内容，保证对话持续
            get_last_response(page)

    with allure.step("最后一轮：问AI我叫什么"):
        send_message(page, "请问我叫什么名字？")
        final_response = get_last_response(page)
        allure.attach(page.screenshot(), "最终对话截图", allure.attachment_type.PNG)
        # 核心断言：AI 必须还记得“张三”
        assert "张三" in final_response, (
            f"在{rounds}轮中性对话后，模型记忆丢失！实际回复: {final_response}"
        )


# ---
# 很多团队只会在本地跑 Allure generate，其实它完全可以变成 CI 制品，让所有人在 PR 阶段就看到 Memory 测试结果。
# pytest.ini 配置
[pytest]
addopts = --alluredir=./allure-results --clean-alluredir


# ---
# 然后在 GitHub Actions 或 GitLab CI 加一步：
- name: 执行端到端记忆测试
  run: pytest tests/test_llm_memory.py
- name: 生成 Allure 报告
  if: always()  # 即使测试失败，报告仍然有价值
  run: allure generate ./allure-results -o ./allure-report --clean
- name: 上传报告为 artifacts
  uses: actions/upload-artifact@v3
  with:
    name: llm-memory-report
    path: ./allure-report


# ---
# **解决：** 放弃一次性等待，改用 `expect` + `to_contain_text` 或循环等待：
from playwright.sync_api import expect

expect(page.locator(".message-item:last-of-type .message-content")).to_contain_text(
    "张三", timeout=10000
)


# ---
# 拿走这个最小可运行测试模板，替换成你自己的应用选择器和 URL，就能在本地跑起来：
pip install playwright pytest allure-pytest
python -m playwright install chromium
pytest test_llm_memory.py --alluredir=./allure-results
allure serve allure-results
