# 测试隔离：整套测试使用独立的临时数据库，避免污染运行期数据、支持重复执行。
import os
import tempfile

os.environ["WORKBENCH_DB"] = os.path.join(
    tempfile.mkdtemp(prefix="workbench-test-"), "workbench.sqlite3"
)
