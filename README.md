# shell

## 导入指定目录下的zshrc文件

```bash
if [[ -d "$directory_to_search" ]]; then
    for file in "$directory_to_search"/zshrc/*.zshrc; do
        if [[ -f "$file" ]]; then
            echo "Sourcing $file"
            source "$file"
        fi
    done
else
    echo "Directory '$directory_to_search' does not exist."
fi
```

## GitHub 凭证（显式读取）

加载 `zshrc/github.zshrc` 只定义函数，交互、非交互和登录 shell 启动均不自动读取凭证。

- `github_auth_refresh`：显式读取 `gh` 当前保存的 github.com 账号，成功后清除当前 shell 的 `GH_TOKEN` 并导出 `GITHUB_TOKEN`。
- `with_gh_token <command> [args...]`：在子 shell 中刷新并执行命令，不改变父 shell 的凭证；刷新失败则不执行命令，命令退出码原样返回。
- 查询固定最多等待 3 秒，超时终止查询进程组；查询失败、返回空值、缺少依赖或变量只读时保留原环境。仅凭证查询受超时限制，用户命令不受影响。
- 运行时依赖 `zsh`、`gh` 和带 POSIX 模块的 `perl`（macOS 系统自带 Perl）；缺少 Perl 时拒绝查询，不退回无超时读取。
- 不打印 token、不写明文 token 缓存、不修改钥匙串 ACL。传入的命令仍需自行避免输出凭证；不要对后续含 token 的命令启用调试输出。
- `GH_PROMPT_DISABLED=1` 只抑制 `gh` 终端提示，不能阻止 macOS 钥匙串授权弹窗。显式调用仍可能触发系统授权，但启动 shell 不会因此调用钥匙串。

隔离回归测试（Python 3.9+，不会调用真实 `gh` 或钥匙串）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_github_auth.py' -v
```

修改仅作用于本工作区文件。部署时需另行将变更合入实际加载的仓库并在新 shell 中加载；已打开 shell 中的旧函数不会自动更新。
