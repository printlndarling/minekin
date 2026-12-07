import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import type { SessionJob } from "../domain/model";
import { SessionJobProgress } from "./SessionJobProgress";

const job: SessionJob = { jobId: "a".repeat(32), phase: "preparing", reason: "",
  fields: { host: "127.0.0.1", port: 25565 }, serverRevision: 1, installed: 5, total: 10,
  outcome: null, inputReleaseFailed: null,
  decisionPolicy: null, decisionPolicySource: null };

describe("启动进度只表达已有记录", () => {
  it("准备条数已经有的文件也算在里面，不称为下载百分比或入服完成", () => {
    render(<SessionJobProgress job={job} />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("value", "5");
    expect(screen.getByRole("progressbar")).toHaveAttribute("max", "10");
    expect(screen.getByText(/已经有的文件也算在里面/)).toBeInTheDocument();
    expect(screen.queryByText(/缓存复用 5/)).toBeNull();
  });
  it.each([0, -1, 4])("总数 %s 不够支持进度时保持未知，不补造100%%", (total) => {
    render(<SessionJobProgress job={{ ...job, total }} />);
    expect(screen.getByRole("progressbar")).not.toHaveAttribute("value");
    expect(screen.getByText("正在等文件清单")).toBeInTheDocument();
  });
  it("监督中从新下载数量解释缓存，不再画准备百分比", () => {
    render(<SessionJobProgress job={{ ...job, phase: "supervising", installed: 0 }} />);
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.getByText(/新取得文件 0 个 · 复用已有文件 10 个/)).toBeInTheDocument();
    expect(screen.getByText(/有没有进世界、能不能操作，仍要看/)).toBeInTheDocument();
  });
  it("失败计数可能是中间进度，不冒充完整缓存清单", () => {
    render(<SessionJobProgress job={{ ...job, phase: "failed", reason: "CLIENT_EXITED", clientExitCode: -9 }} />);
    expect(screen.queryByText(/缓存复用/)).toBeNull();
    expect(screen.getByText(/游戏进程退出码 -9/)).toBeInTheDocument();
  });
  it("准备期间取消并结束时不把处理条数改称新下载或缓存命中", () => {
    render(<SessionJobProgress job={{ ...job, phase: "ended", reason: "START_CANCELLED" }} />);
    expect(screen.queryByText(/缓存复用/)).toBeNull();
    expect(screen.getByText(/START_CANCELLED/)).toBeInTheDocument();
  });
  it("监督中断不意味着客户端已消失，释放失败仍显示告警", () => {
    render(<SessionJobProgress job={{ ...job, phase: "interrupted", inputReleaseFailed: true }} />);
    expect(screen.getByText(/游戏进程可能还在/)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("没有确认按键已经松开");
  });
});

describe("本次启动的决策模式读数", () => {
  it("显示启动那一刻记下的实际模式与来源，并说明保存的设置只是下一次启动的输入", () => {
    render(<SessionJobProgress job={{ ...job, phase: "ended", decisionPolicy: "rules", decisionPolicySource: "environment" }} />);
    const row = screen.getByTestId("session-job-decision-policy");
    expect(row).toHaveTextContent("这次启动用");
    expect(row).toHaveTextContent("rules");
    expect(row).toHaveTextContent("启动时设置");
    const note = screen.getByTestId("session-job-policy-note");
    expect(note).toHaveTextContent("启动那一刻记下");
    expect(note).toHaveTextContent("下次启动");
    expect(note).toHaveTextContent("启动时另外设置的值优先");
    expect(note).toHaveTextContent("也不会改这条记录");
  });

  it("配置来源标注为保存的设置；旧记录未记录时不显示 mode 词", () => {
    render(<SessionJobProgress job={{ ...job, phase: "ended", decisionPolicy: "model", decisionPolicySource: "config" }} />);
    const row = screen.getByTestId("session-job-decision-policy");
    expect(row).toHaveTextContent("保存的设置");
    expect(row).toHaveTextContent("model");
  });

  it("旧作业没有该字段：显示没有记下来，绝不回填默认 model 或 rules", () => {
    render(<SessionJobProgress job={job} />);
    const row = screen.getByTestId("session-job-decision-policy");
    expect(row).toHaveTextContent("没有记下来");
    expect(row).not.toHaveTextContent("model");
    expect(row).not.toHaveTextContent("rules");
  });
});
