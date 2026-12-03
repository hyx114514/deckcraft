# 推送 req2deck 到 GitHub

仓库已经在 `C:\Users\HYX0715\Tianxi\req2deck` 初始化并提交好了（3 个 commit，分支 `main`）。
这台机器上没有 `gh`、没有配 git 身份、没有 SSH key，所以推送这一步需要你来做。

## 1. 在 GitHub 上建一个空仓库

打开 https://github.com/new ，名字填 `req2deck`，**不要**勾选 README / .gitignore / license
（本地已经有内容了），创建后拿到地址，形如：

```
https://github.com/<你的用户名>/req2deck.git
```

## 2. 关联并推送

在 Git Bash 里执行（把 `<你的用户名>` 换成实际的）：

```bash
cd /c/Users/HYX0715/Tianxi/req2deck
git remote add origin https://github.com/<你的用户名>/req2deck.git
git push -u origin main
```

推送时会弹浏览器让你登录 GitHub，授权一次即可。

## 3. 推送后确认

```bash
git remote -v          # 应显示 origin
git log --oneline      # 应有 3 条提交
```

浏览器打开仓库页，应该能看到 `README.md` 正常渲染、`.github/workflows/ci.yml` 出现在
Actions 标签下并自动跑起来（Python 测试矩阵 + 插件测试）。

## 4. 把 README 里的占位符换掉

文档里有一处待填的仓库地址，推送后改成你的真实地址：

- `README.md` 里的 `<this-repo-url>`（Install 那节）
- `README.md` 里的 `<owner>`（dsh 插件安装那节）

改完再提交一次：

```bash
git add README.md
git commit -m "Point install docs at the real repository URL"
git push
```

## 说明

- 提交作者目前写的是 `hyx114514 <2149119044@qq.com>`（取自本机已有仓库的本地配置）。
  如果想换，先 `git config --global user.name/user.email` 设好，再
  `git commit --amend --reset-author` 修改最后一次提交。
- 仓库里 `dsh-plugin/package.json` 的 `repository` 字段已经被移除，避免写死错误地址；
  发布到 npm 前再加回正确的 URL 即可。
