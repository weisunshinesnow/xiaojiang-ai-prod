# PDF 表格拆完，答案就歪了：跨页表和合并格入库前怎么校验

文章链接：<https://blog.csdn.net/wei_wei10/article/details/173190655>

这里放文章配套的最小可复制资产：一份入库检查表、一个归一化表格 JSON 样例，以及一个只依赖 Python 标准库的质检脚本。它们不负责 OCR 或 PDF 版面识别，负责在解析结果进入 RAG/知识库前，把明显的行列、页码、单位、脚注和出处问题拦下来。

## 文件说明

| 文件 | 用途 |
|---|---|
| `PDF表格解析检查表.csv` | 15 项表格解析与入库检查，覆盖输入分型、网格还原、跨页续表、单位脚注、出处、序列化、机器质检和人工复核。 |
| `table_rows.example.json` | 采购付款规则的教学样例，包含多级表头、跨页、纵向合并字段、脚注、页码和自解释检索文本。 |
| `validate_table_rows.py` | 对归一化 JSON 做结构校验：必填字段、百分比范围、页码、重复 ID、表头列、检索文本、脚注关联和跨页合并标记。 |

## 快速运行

需要 Python 3.10+，不需要安装第三方依赖。

```bash
python validate_table_rows.py table_rows.example.json
```

正常时输出：

```text
质检通过：1 张表、5 行。结构、页码、百分比、出处和脚注关联均正常。
```

也可以批量检查自己的归一化结果：

```bash
python validate_table_rows.py your-table.json
```

传入 JSON 数组时，脚本会把每个元素当作一张表依次校验；存在错误时返回非零退出码，适合接到入库流水线或 CI 里。

## 建议的 JSON 最小契约

每张表至少包含：

- `table_id`、`doc_title`、`title`：表和文档标识；
- `page_start`、`page_end`：页码范围；
- `header_paths`：展开后的完整列路径，例如 `付款条件 / 验收`；
- `footnotes`：脚注标记和解释；
- `rows[].cells`：列名到单元格值的映射；
- `rows[].page`：该行所在页码；
- `rows[].text`：可直接用于检索的自解释行文本；
- `rows[].filled_fields`：由合并区域向下填充的字段；
- `warnings`：跨页合并、重复表头清理等处理记录。

真实项目里还可以补充 `bbox`、解析器名称、置信度、文档版本和生效日期。

## 使用边界

- 样例中的采购付款规则是为讲解构造的脱敏数据，不代表任何公司的真实制度。
- 脚本只校验结构和显式口径，不能判断 OCR 是否认错数字，也不能替代业务复核。
- 扫描件、无线表、复杂跨页和低置信单元格，仍应结合原 PDF 页面截图做人工抽检。
- 解析器可以按项目替换为 pdfplumber、Camelot、PaddleOCR PP-StructureV3、Docling 或其他服务；只要输出符合上面的 JSON 契约，后续校验和行级入库逻辑可以复用。
