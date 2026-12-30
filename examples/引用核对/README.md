# 给两篇文章做一次引用核对

这份稿子特意写错了几处，不是可直接引用的参考文献表。在仓库根目录运行：

```text
python -X utf8 tools/zju_skills.py run citations examples/引用核对/练习稿.md --library examples/引用核对/文献库.bib --output check.md
```

练习稿中的 [3] 在文末找不到；文末 [4] 没被正文引用，且它和 [2] 共用同一 DOI；[2] 的年与库中不同。另有一个置信区间形似编号，程序会标成待判断。它不是第五条错引。修稿时先查原始出处，不能把 [3] 直接改成 [4]。

原文：[Harris 等，2020](https://doi.org/10.1038/s41586-020-2649-2) 和 [Rougier 等，2014](https://doi.org/10.1371/journal.pcbi.1003833)。第一条作者仅保留首位和 others 供练习使用。改用实际稿件请带上自己的文献库。
