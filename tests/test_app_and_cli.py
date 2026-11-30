"""
End-to-end app routing/page tests, external evaluator CLI tests, and theme coverage tests.
"""

import importlib
import sys
from contextlib import nullcontext

import auth
import evaluate_external
import theme
from data import DEFAULT_DATASET_PATH


class _FakeCol:
    def __init__(self, parent):
        self._parent = parent

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def metric(self, *args, **kwargs):
        self._parent.metrics.append((args, kwargs))


class _FakeSidebar:
    def __init__(self, parent):
        self._parent = parent
        self.radio_value = "🏠  Dashboard"

    def markdown(self, body, unsafe_allow_html=False):
        self._parent.markdowns.append(body)

    def radio(self, label, options, **kwargs):
        return self.radio_value if self.radio_value in options else options[0]


class _FakeStreamlit:
    def __init__(self):
        self.session_state = {}
        self.markdowns = []
        self.errors = []
        self.warnings = []
        self.infos = []
        self.successes = []
        self.metrics = []
        self.downloads = []
        self.charts = []
        self.dataframes = []
        self.sidebar = _FakeSidebar(self)

        self.text_inputs = []
        self.number_value = 45
        self.multiselect_value = []
        self.selectbox_value = "light"
        self.form_submit_value = False
        self.button_values = {}

    def set_page_config(self, **kwargs):
        pass

    def cache_resource(self, fn):
        return fn

    def columns(self, spec, **kwargs):
        count = spec if isinstance(spec, int) else len(spec)
        return [_FakeCol(self) for _ in range(count)]

    def form(self, *args, **kwargs):
        return nullcontext()

    def expander(self, *args, **kwargs):
        return nullcontext()

    def text_input(self, label, **kwargs):
        if self.text_inputs:
            return self.text_inputs.pop(0)
        return ""

    def number_input(self, label, **kwargs):
        return self.number_value

    def multiselect(self, label, options, **kwargs):
        return self.multiselect_value

    def selectbox(self, label, options, **kwargs):
        return self.selectbox_value

    def form_submit_button(self, *args, **kwargs):
        return self.form_submit_value

    def button(self, label, key=None, **kwargs):
        return self.button_values.get(key or label, False)

    def download_button(self, label, data, file_name, mime=None, **kwargs):
        self.downloads.append({"label": label, "data": data, "file_name": file_name, "mime": mime})

    def markdown(self, body, unsafe_allow_html=False):
        self.markdowns.append(body)

    def write(self, *args, **kwargs):
        pass

    def subheader(self, *args, **kwargs):
        pass

    def caption(self, *args, **kwargs):
        pass

    def divider(self):
        pass

    def dataframe(self, df, **kwargs):
        self.dataframes.append(df)

    def altair_chart(self, chart, **kwargs):
        self.charts.append(chart)

    def error(self, msg):
        self.errors.append(msg)

    def warning(self, msg):
        self.warnings.append(msg)

    def info(self, msg):
        self.infos.append(msg)

    def success(self, msg):
        self.successes.append(msg)

    def stop(self):
        raise RuntimeError("st.stop called")

    def rerun(self):
        self.session_state["_reran"] = True


def test_app_pages_and_routing(tmp_path, monkeypatch):
    fake_st = _FakeStreamlit()
    test_db = str(tmp_path / "app_test.db")
    monkeypatch.setattr(auth, "DB_PATH", test_db)
    auth.init_db(test_db)

    monkeypatch.setitem(sys.modules, "streamlit", fake_st)
    monkeypatch.setattr(theme, "st", fake_st)

    if "app" in sys.modules:
        del sys.modules["app"]
    app_mod = importlib.import_module("app")
    monkeypatch.setattr(app_mod, "st", fake_st)

    # 1. Register a user via register_page
    fake_st.text_inputs = ["dr_tester", "SecurePass123"]
    fake_st.form_submit_value = True
    app_mod.register_page()
    assert any("Account created" in s for s in fake_st.successes)

    # 2. Failed login triggers error via authenticate_user_with_status
    fake_st.text_inputs = ["dr_tester", "WrongPassword"]
    fake_st.form_submit_value = True
    app_mod.login_page()
    assert any("Invalid username" in e for e in fake_st.errors)

    # 3. Successful login populates session_state
    fake_st.text_inputs = ["dr_tester", "SecurePass123"]
    fake_st.form_submit_value = True
    app_mod.login_page()
    assert fake_st.session_state["username"] == "dr_tester"
    assert fake_st.session_state["user_id"] is not None

    # 4. Dashboard prediction with emergency red-flag symptoms + sanitized PDF filename
    fake_st.text_inputs = ["../../Alice<script>"]
    fake_st.number_value = 52
    fake_st.multiselect_value = ["chest_pain", "sweating", "shortness_of_breath"]
    fake_st.form_submit_value = True
    app_mod.dashboard_page()
    assert any("emergency" in e.lower() for e in fake_st.errors)
    assert len(fake_st.downloads) == 1
    assert fake_st.downloads[0]["file_name"] == "Clinical_Report_Alice_script.pdf"
    assert fake_st.downloads[0]["data"].startswith(b"%PDF")

    # 5. Dashboard prediction with weak input (<2 symptoms)
    fake_st.text_inputs = ["Bob"]
    fake_st.multiselect_value = ["cough"]
    fake_st.form_submit_value = True
    app_mod.dashboard_page()
    assert any("Not enough information" in w for w in fake_st.warnings)

    # 6. History page displays saved assessments and sanitized CSV export
    fake_st.downloads.clear()
    app_mod.history_page()
    assert len(fake_st.dataframes) >= 1
    assert fake_st.downloads[0]["file_name"] == "assessment_history_dr_tester.csv"

    # 7. Settings page theme toggle & logout
    fake_st.selectbox_value = "dark"
    app_mod.settings_page()
    assert fake_st.session_state["theme"] == "dark"

    app_mod.logout_action()
    assert fake_st.session_state["user_id"] is None

    # Clean up cached fake module so later imports use real streamlit if needed
    sys.modules.pop("app", None)


def test_evaluate_external_cli(capsys):
    evaluate_external.evaluate_external_dataset(DEFAULT_DATASET_PATH)
    captured = capsys.readouterr()
    assert "EXTERNAL DATASET EVALUATION" in captured.out
    assert "Evaluation successfully completed." in captured.out


def test_theme_helpers_and_assets(monkeypatch):
    rendered = []
    monkeypatch.setattr(theme.st, "markdown", lambda body, unsafe_allow_html=False: rendered.append(body))

    theme.apply_custom_theme("light")
    theme.apply_auth_theme()
    theme.render_category_pills()
    theme.render_auth_brand_badge()
    theme.render_auth_hero_panel()
    uri = theme.get_auth_hero_data_uri()
    b64 = theme.get_auth_hero_b64()

    assert len(rendered) == 5
    assert uri.startswith("data:image/") or uri == ""
    assert isinstance(b64, str)
