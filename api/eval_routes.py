# -*- coding: utf-8 -*-
"""
评测模块 API 路由
提供评测数据集生成、评测执行、报告查询等接口
"""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Request
from pydantic import BaseModel, Field

from api.deps import get_current_user, require_admin
from evaluation.dataset import DatasetGenerator, DatasetManager
from evaluation.report import ReportGenerator
from evaluation.runner import EvalRunner
from evaluation.schemas import (
    EvalDataset,
    EvalReport,
    GenerateDatasetRequest,
    RunEvalRequest,
)
from utils.logger import logger

eval_router = APIRouter(prefix="/api/eval", tags=["评测"])


# ==================== 请求/响应模型 ====================


class GenerateDatasetResponse(BaseModel):
    message: str
    dataset_path: str
    question_count: int


class RunEvalResponse(BaseModel):
    message: str
    report_json_path: str
    report_md_path: str
    summary: dict


class ReportListItem(BaseModel):
    filename: str
    created_at: str
    dataset_name: str
    total_questions: int
    pass_rate: float


# ==================== 接口 ====================


@eval_router.post("/generate-dataset", response_model=GenerateDatasetResponse)
async def generate_dataset(
    request: GenerateDatasetRequest,
    user: dict = Depends(get_current_user),
):
    """
    自动生成评测数据集（仅管理员）

    支持两种数据源：
    - qdrant: 从 Qdrant 知识库采样文档
    - file: 从本地文件生成
    """
    await require_admin(user)

    app = _get_app()
    agent = _get_agent(app)

    generator = DatasetGenerator(agent.llm_client, agent.qdrant_store)

    try:
        if request.source == "qdrant":
            dataset = await generator.generate_from_qdrant(
                sample_size=request.sample_size,
                num_questions_per_doc=request.num_questions_per_doc,
                collection_name=request.collection_name,
                dataset_name=f"qdrant-eval-{datetime.now().strftime('%Y%m%d')}",
            )
        elif request.source == "file":
            if not request.file_paths:
                raise HTTPException(status_code=400, detail="source=file 时必须提供 file_paths")
            dataset = await generator.generate_from_files(
                file_paths=request.file_paths,
                num_questions_per_doc=request.num_questions_per_doc,
                dataset_name=f"file-eval-{datetime.now().strftime('%Y%m%d')}",
            )
        else:
            raise HTTPException(status_code=400, detail=f"不支持的数据源: {request.source}")

        DatasetManager.save(dataset, request.output_path)

        return GenerateDatasetResponse(
            message="评测数据集生成成功，请人工审核后使用",
            dataset_path=request.output_path,
            question_count=len(dataset.questions),
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"生成评测数据集失败: {e}")
        raise HTTPException(status_code=500, detail=f"生成失败: {str(e)}")


@eval_router.post("/run", response_model=RunEvalResponse)
async def run_evaluation(
    request: RunEvalRequest,
    user: dict = Depends(get_current_user),
):
    """
    运行评测任务（仅管理员）

    同步执行评测，返回完整报告。对于大型数据集可能耗时较长。
    """
    await require_admin(user)

    app = _get_app()
    agent = _get_agent(app)

    # 加载数据集
    try:
        dataset = DatasetManager.load(request.dataset_path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"加载数据集失败: {str(e)}")

    if not dataset.questions:
        raise HTTPException(status_code=400, detail="数据集为空")

    # 执行评测
    runner = EvalRunner(agent)
    try:
        report = await runner.run(
            dataset=dataset,
            concurrency=request.concurrency,
            top_k=request.top_k,
            retrieval_only=request.retrieval_only,
        )
    except Exception as e:
        logger.error(f"评测执行失败: {e}")
        raise HTTPException(status_code=500, detail=f"评测执行失败: {str(e)}")

    # 保存报告
    output_dir = "./eval_reports"
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = f"{output_dir}/eval_{timestamp}.json"
    md_path = f"{output_dir}/eval_{timestamp}.md"

    ReportGenerator.generate_json(report, json_path)
    ReportGenerator.generate_markdown(report, md_path)

    return RunEvalResponse(
        message="评测完成",
        report_json_path=json_path,
        report_md_path=md_path,
        summary=report.summary.model_dump(),
    )


# ==================== 数据集管理 ====================


@eval_router.get("/datasets")
async def list_datasets(user: dict = Depends(get_current_user)):
    """列出所有评测数据集文件"""
    import yaml

    # 在常见位置搜索数据集文件
    search_dirs = [Path("."), Path("./eval_datasets"), Path("./evaluation")]
    datasets = []

    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for f in list(search_dir.glob("*.yaml")) + list(search_dir.glob("*.yml")):
            try:
                data = yaml.safe_load(f.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "questions" in data:
                    datasets.append({
                        "filename": str(f).replace("\\", "/"),
                        "name": data.get("name", f.stem),
                        "description": data.get("description", ""),
                        "question_count": len(data.get("questions", [])),
                    })
            except Exception:
                continue

    return datasets


@eval_router.get("/datasets/{filename:path}")
async def get_dataset_detail(filename: str, user: dict = Depends(get_current_user)):
    """获取评测数据集详情"""
    import yaml

    p = Path(filename)
    if not p.exists():
        raise HTTPException(status_code=404, detail="数据集文件不存在")

    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取数据集失败: {str(e)}")


# ==================== 评测报告 ====================


@eval_router.get("/reports", response_model=list[ReportListItem])
async def list_reports(user: dict = Depends(get_current_user)):
    """列出所有评测报告"""
    report_dir = Path("./eval_reports")
    if not report_dir.exists():
        return []

    reports = []
    for f in sorted(report_dir.glob("eval_*.json"), reverse=True):
        try:
            import json
            data = json.loads(f.read_text(encoding="utf-8"))
            reports.append(ReportListItem(
                filename=f.name,
                created_at=data.get("generated_at", ""),
                dataset_name=data.get("dataset_name", ""),
                total_questions=data.get("total_questions", 0),
                pass_rate=data.get("summary", {}).get("pass_rate", 0.0),
            ))
        except Exception:
            continue

    return reports


@eval_router.get("/reports/{filename}")
async def get_report(filename: str, user: dict = Depends(get_current_user)):
    """获取评测报告详情"""
    report_path = Path(f"./eval_reports/{filename}")
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="报告不存在")

    import json
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取报告失败: {str(e)}")


@eval_router.get("/reports/{filename}/markdown")
async def get_report_markdown(filename: str, user: dict = Depends(get_current_user)):
    """获取评测报告的 Markdown 版本"""
    md_filename = filename.replace(".json", ".md")
    report_path = Path(f"./eval_reports/{md_filename}")
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Markdown 报告不存在")

    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(
        content=report_path.read_text(encoding="utf-8"),
        media_type="text/markdown; charset=utf-8",
    )


# ==================== 工具函数 ====================


def _get_app():
    """获取 FastAPI app 实例（用于访问 app.state）"""
    from api.app import app
    return app


def _get_agent(app):
    """获取 Agent 实例"""
    agent = getattr(app.state, "agent", None)
    if not agent:
        raise HTTPException(status_code=503, detail="Agent 未初始化，请稍后重试")
    return agent
