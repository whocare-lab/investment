"""給 AI 或命令列使用：python app/cli.py 2330，或 python app/cli.py 台積電 瑞昱 帆宣。輸出 JSON。"""
import json, sys, types
from pathlib import Path
import data
from neutral import ENGINE_TEXT, swap

HERE = Path(__file__).resolve().parent
NOTE = "這是用固定規則算出的研究工具，不是投資建議，也不推薦任何股票。短期分數的預測力有限，請連同歷史賺錢機率一起說明。"


def load_engine():
    """載入中性說法的分析程式。"""
    m = types.ModuleType("engine"); m.__file__ = str(HERE / "engine.py")
    exec(compile(swap((HERE / "engine.py").read_text("utf-8"), ENGINE_TEXT), m.__file__, "exec"), m.__dict__)
    return m


def main(names):
    if not 1 <= len(names) <= 3: return {"error": "請輸入一到三檔股票的名稱或代號。"}
    engine = load_engine(); codes = []
    try:
        for n in names:
            row, hits = engine.resolve(n[:60])
            if not row: return {"error": f"找不到「{n}」，請改用股票代號。", "choices": hits}
            if row["code"] not in codes: codes.append(row["code"])
        r = engine.analyze(codes[0]) if len(codes) == 1 else engine.compare(codes)
    except data.DataError as e: return {"error": str(e)}
    for k in ("chart", "bal_hist", "features"): r.pop(k, None)  # 畫圖用的長資料，AI 不需要
    return dict(note=NOTE, **engine.clean(r))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); result = main(sys.argv[1:])
    print(json.dumps(result, ensure_ascii=False, indent=1)); sys.exit(1 if "error" in result else 0)
