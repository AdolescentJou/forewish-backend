"""
文本聚类与话题识别系统，暂时未用到

功能概述：
1. TextClusteringSystem - 基础聚类引擎：对中文文本进行 TF-IDF 向量化 + 层次聚类，支持增量预测
2. TopicIdentifier    - 话题识别服务：封装聚类引擎，提供持久化、话题识别、Agent 上下文生成等能力

使用场景：
  - 作为 Agent 意图识别的前置环节，先做话题粗筛，缩小场景范围
  - 自动发现用户咨询热点话题，辅助运营决策
  - 相似问题聚合与推荐

技术栈：
  - jieba：中文分词 + TextRank 关键词提取
  - scikit-learn：TF-IDF 向量化、层次聚类（AgglomerativeClustering）、余弦相似度
  - joblib：模型持久化（序列化/反序列化）
  - numpy：向量运算
"""

import json
import os
import re
import string
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import jieba
import jieba.analyse
import joblib
import numpy as np
from loguru import logger
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ============================================================================
# 第一部分：基础聚类引擎
# ============================================================================


class TextClusteringSystem:
    """
    文本聚类系统（基础引擎）

    职责：
    - 对一批文本进行 TF-IDF 向量化 + 层次聚类
    - 为每个聚类分配 UUID 标识
    - 支持增量式 predict：新文本要么归入已有聚类，要么创建新聚类
    - 提取每个聚类的关键词

    注意：本类仅做内存级计算，不负责持久化。持久化由 TopicIdentifier 负责。
    """

    def __init__(self, stopwords_path: Optional[str] = None, n_clusters: int = 5):
        """
        初始化聚类系统

        Args:
            stopwords_path: 停用词文件路径，为 None 时使用内置停用词
            n_clusters: 初始聚类数量（仅 fit 阶段使用，predict 阶段可动态扩展）
        """
        self.stopwords = self._load_stopwords(stopwords_path)

        # TF-IDF 向量化器：将文本转换为数值向量
        self.vectorizer = TfidfVectorizer()

        # 层次聚类模型：使用 Ward 链接法（最小化类内方差）
        self.cluster_model = AgglomerativeClustering(
            n_clusters=n_clusters, linkage="ward"
        )

        # ---- 以下属性在 fit/predict 后填充 ----
        self.clusters: Optional[List[str]] = None  # 每条文本对应的聚类UUID
        self.cluster_centers: List[np.ndarray] = []  # 聚类中心向量列表（按索引顺序）
        self.cluster_index_to_uuid: Dict[int, str] = {}  # 数字索引 -> UUID
        self.cluster_uuid_to_index: Dict[str, int] = {}  # UUID -> 数字索引
        self.corpus: List[str] = []  # 预处理后的语料
        self.tfidf_matrix = None  # TF-IDF 矩阵
        self.keywords_per_cluster: Dict[str, List[str]] = {}  # 聚类UUID -> 关键词列表

    def _load_stopwords(self, path: Optional[str]) -> set:
        """
        加载停用词集合

        Args:
            path: 停用词文件路径，每行一个停用词

        Returns:
            停用词集合
        """
        if not path:
            # 内置基础中文停用词（实际生产中建议使用更完整的停用词表）
            return {
                "的", "了", "在", "是", "我", "有", "和", "就",
                "不", "人", "都", "一", "一个", "上", "也", "很",
                "到", "说", "要", "去", "你", "会", "着", "没有",
                "看", "好", "自己", "这",
            }

        with open(path, "r", encoding="utf-8") as f:
            return set(line.strip() for line in f.readlines())

    def _preprocess_text(self, text: str) -> str:
        """
        预处理文本：去除特殊字符 → jieba 分词 → 去除停用词

        Args:
            text: 原始文本

        Returns:
            预处理后的文本（空格分隔的词语）
        """
        # 1. 去除英文标点和特殊字符
        text = re.sub(f"[{re.escape(string.punctuation)}]", " ", text)
        # 2. 合并多余空格
        text = re.sub(r"\s+", " ", text).strip()
        # 3. jieba 分词
        words = jieba.cut(text)
        # 4. 去除停用词和单字词（单字词通常信息量低）
        words = [word for word in words if word not in self.stopwords and len(word) > 1]

        return " ".join(words)

    def fit(self, texts: List[str]) -> List[str]:
        """
        对文本进行初始聚类

        流程：预处理 → TF-IDF向量化 → 层次聚类 → 生成UUID → 计算中心 → 提取关键词

        Args:
            texts: 原始文本列表

        Returns:
            每条文本对应的聚类UUID列表
        """
        # 预处理所有文本
        self.corpus = [self._preprocess_text(text) for text in texts]

        # TF-IDF 向量化：fit_transform 同时学习词表并转换文本
        self.tfidf_matrix = self.vectorizer.fit_transform(self.corpus)

        # 层次聚类：得到每条文本的数字聚类ID（如 0, 1, 2）
        numeric_clusters = self.cluster_model.fit_predict(self.tfidf_matrix.toarray())

        # ====================================================================
        # 将数字聚类ID映射为UUID
        # ====================================================================
        #
        # 为什么要这步？
        # 层次聚类算法返回的是简单数字（如 [0, 0, 1, 2, 1, 0]），
        # 表示"第1条文本属于聚类0，第2条也属于聚类0，第3条属于聚类1..."
        # 但数字 ID 有局限性：
        #   - 不同批次训练出的数字可能冲突（两次训练都有"聚类0"但含义不同）
        #   - 不适合作为数据库主键或跨服务传递
        # 所以要给每个数字聚类分配一个全局唯一的 UUID。
        #
        # 举例：假设 numeric_clusters = [0, 0, 1, 2, 1, 0]
        # ====================================================================

        # 第一步：提取所有不重复的数字聚类ID，并排序
        # set() 去重：{0, 1, 2}，sorted() 排序：[0, 1, 2]
        unique_numeric_ids = sorted(set(numeric_clusters))

        # 初始化两个双向映射字典
        self.cluster_index_to_uuid = {}  # 数字 → UUID（正向查找）
        self.cluster_uuid_to_index = {}  # UUID → 数字（反向查找）

        # 第二步：为每个数字聚类ID生成一个UUID，并建立双向映射
        # 遍历 [0, 1, 2]，分别生成 UUID
        for numeric_id in unique_numeric_ids:
            # 生成一个随机UUID，如 "a3f8e2b1-7c4d-4e5f-9a1b-2c3d4e5f6a7b"
            cluster_uuid = str(uuid.uuid4())
            # 正向映射：0 → "a3f8e2b1-..."
            self.cluster_index_to_uuid[numeric_id] = cluster_uuid
            # 反向映射："a3f8e2b1-..." → 0
            self.cluster_uuid_to_index[cluster_uuid] = numeric_id
        # 映射建立完毕后，例如：
        # cluster_index_to_uuid = {0: "a3f8...", 1: "b5c9...", 2: "d7e1..."}
        # cluster_uuid_to_index = {"a3f8...": 0, "b5c9...": 1, "d7e1...": 2}

        # 第三步：将每条文本的数字聚类ID替换为UUID
        # 原始: numeric_clusters = [0, 0, 1, 2, 1, 0]
        # 转换后: self.clusters = ["a3f8...", "a3f8...", "b5c9...", "d7e1...", "b5c9...", "a3f8..."]
        # 这样每条文本就有了一个UUID标识，表示它属于哪个话题
        self.clusters = [
            self.cluster_index_to_uuid[numeric_id] for numeric_id in numeric_clusters
        ]

        # 计算每个聚类的中心向量（用于后续 predict 时计算相似度）
        self._calculate_cluster_centers()

        # 提取每个聚类的代表性关键词（用于话题描述）
        self._extract_keywords_per_cluster()

        return self.clusters

    def _calculate_cluster_centers(self):
        """
        计算每个聚类的中心向量

        什么是"中心向量"？
          想象每个聚类是一群点，中心向量就是这群点的"重心"。
          它是该聚类下所有文本向量的平均值。

        为什么需要中心向量？
          后续 predict() 时，新来一条文本，只需要和几个中心比较，
          而不是和所有历史文本逐一比较，大大提高效率。

        举例（简化为2维向量便于理解）：
          聚类A 有3条文本，向量分别是：
            文本1: [0.3, 0.8]
            文本2: [0.4, 0.7]
            文本3: [0.2, 0.9]
          中心向量 = [(0.3+0.4+0.2)/3, (0.8+0.7+0.9)/3] = [0.3, 0.8]
        """
        # 初始化为空列表，后面按顺序追加每个聚类的中心
        self.cluster_centers = []

        # 获取所有不重复的聚类UUID
        unique_uuids = set(self.clusters)

        # 按数字索引顺序排列UUID
        # 为什么要排序？因为 cluster_centers 是一个列表（有序），
        # 我们需要保证 centers[0] 对应第0个聚类，centers[1] 对应第1个聚类...
        # 这样在 predict 时通过下标就能找到对应的UUID
        sorted_uuids = sorted(
            unique_uuids,
            key=lambda u: self.cluster_uuid_to_index.get(u, float("inf")),
        )

        for cluster_uuid in sorted_uuids:
            # ---- 布尔索引：筛选出属于当前聚类的文本向量 ----
            # 生成一个布尔数组，和 self.clusters 等长
            # 例如 self.clusters = ["a3f8", "a3f8", "b5c9", "d7e1"]
            # 当 cluster_uuid = "a3f8" 时：
            #   mask = [True, True, False, False]
            mask = np.array([cid == cluster_uuid for cid in self.clusters])

            # 用 mask 从 TF-IDF 矩阵中取出对应的行（向量）
            # 相当于只取 mask 为 True 的那几行
            # 例如 mask = [True, True, False, False] → 取第0、1行
            cluster_vectors = self.tfidf_matrix.toarray()[mask]

            # 取均值：沿 axis=0（按列）计算平均值，得到一个向量
            # 如果有3条文本，每条是100维向量，结果是1个100维向量
            center = np.mean(cluster_vectors, axis=0)

            # 按顺序追加到列表中
            self.cluster_centers.append(center)

    def _extract_keywords_per_cluster(self, top_n: int = 5):
        """
        使用 TextRank 算法提取每个聚类的代表性关键词

        什么是关键词提取？
          从一堆文本中自动找出最能代表主题的词。
          比如信用卡话题的关键词可能是：["信用卡", "办理", "申请", "额度", "还款"]

        为什么用 TextRank？
          TextRank 是一种基于图排序的无监督算法（类似 Google 的 PageRank），
          不需要训练数据就能从文本中提取重要的词。jieba 库内置了该算法。

        Args:
            top_n: 每个聚类提取的关键词数量，默认5个
        """
        # 用字典存储：{聚类UUID: [关键词列表]}
        self.keywords_per_cluster = {}
        unique_uuids = set(self.clusters)

        for cluster_uuid in unique_uuids:
            # 找出属于当前聚类的所有预处理后的文本
            # 例如聚类A包含文本0、1、5，就把 corpus[0]、corpus[1]、corpus[5] 取出来
            cluster_corpus = [
                self.corpus[j]
                for j in range(len(self.corpus))
                if self.clusters[j] == cluster_uuid
            ]
            # 把多条文本合并成一个大字符串，方便整体提取关键词
            cluster_text = " ".join(cluster_corpus)

            # 用 jieba 的 TextRank 提取 top_n 个关键词
            # withWeight=False 表示只返回词语，不返回权重分数
            keywords = jieba.analyse.textrank(
                cluster_text, topK=top_n, withWeight=False
            )
            self.keywords_per_cluster[cluster_uuid] = keywords

    def predict(self, new_texts: List[str], threshold: float = 0.3) -> List[str]:
        """
        对新文本进行增量聚类预测

        核心逻辑（对每一条新文本）：
        1. 预处理 + 用已有词表向量化
        2. 和每个聚类中心算余弦相似度
        3. 找到最相似的聚类
        4. 相似度够高（≥阈值）→ 归入该聚类
           相似度太低（<阈值）→ 说明是全新话题，创建新聚类

        什么是余弦相似度？
          衡量两个向量方向的相似程度，值在 -1 ~ 1 之间：
            1.0  = 方向完全相同（非常相似）
            0.0  = 正交（完全无关）
           -1.0  = 方向完全相反
          在文本场景中，一般 > 0.3 就算有一定相关性了。

        Args:
            new_texts: 新的文本列表
            threshold: 相似度阈值，低于此值则创建新聚类（默认 0.3）

        Returns:
            新文本对应的聚类UUID列表
        """
        # 第一步：预处理新文本（分词、去停用词，和训练时一样的流程）
        processed_texts = [self._preprocess_text(text) for text in new_texts]

        # 第二步：向量化
        # 重要：这里用的是 transform() 而不是 fit_transform()！
        # - fit_transform() = 重新学习词表 + 转换（训练时用）
        # - transform()     = 用已有词表转换（预测时用）
        # 如果用 fit_transform()，词表会变，和训练时的向量就不可比了
        new_tfidf = self.vectorizer.transform(processed_texts)

        # 存储每条新文本的聚类结果
        new_clusters = []

        # 获取所有现有聚类UUID，按索引排序
        # 排序是为了和 self.cluster_centers 列表的顺序对应
        # 即 sorted_uuids[0] 对应 cluster_centers[0]，以此类推
        sorted_uuids = sorted(
            set(self.clusters),
            key=lambda u: self.cluster_uuid_to_index.get(u, float("inf")),
        )

        # 第三步：逐条处理新文本
        for _, tfidf in enumerate(new_tfidf.toarray()):
            # 3.1 计算这条新文本和每个聚类中心的余弦相似度
            # 假设有3个聚类中心，结果可能是：[0.85, 0.12, 0.21]
            similarities = [
                cosine_similarity([tfidf], [center])[0][0]
                for center in self.cluster_centers
            ]

            # 3.2 找到最大相似度及其对应的聚类
            max_sim = max(similarities)                    # 最大值，如 0.85
            max_cluster_index = similarities.index(max_sim)  # 最大值的下标，如 0
            max_cluster_uuid = sorted_uuids[max_cluster_index]  # 对应的UUID

            # 3.3 根据阈值决定：归入已有聚类 or 创建新聚类
            if max_sim >= threshold:
                # ---- 相似度足够高，归入已有聚类 ----
                # 例如：0.85 ≥ 0.3，说明新文本和聚类A很像，归入聚类A
                new_clusters.append(max_cluster_uuid)

                # 更新聚类中心：取旧中心和新向量的均值
                # 这是一种简化的增量更新方式
                # 例如：旧中心 [0.3, 0.8] + 新向量 [0.35, 0.75]
                #       → 新中心 [(0.3+0.35)/2, (0.8+0.75)/2] = [0.325, 0.775]
                self.cluster_centers[max_cluster_index] = np.mean(
                    [self.cluster_centers[max_cluster_index], tfidf], axis=0
                )
            else:
                # ---- 相似度太低，创建新聚类 ----
                # 例如：0.08 < 0.3，说明新文本和所有已知话题都不像，是新话题
                new_cluster_uuid = str(uuid.uuid4())
                logger.info(f"创建新聚类: {new_cluster_uuid}")
                new_clusters.append(new_cluster_uuid)

                # 给新聚类分配索引编号（在已有聚类数量的基础上+1）
                new_cluster_index = len(self.cluster_centers)
                # 建立双向映射
                self.cluster_uuid_to_index[new_cluster_uuid] = new_cluster_index
                self.cluster_index_to_uuid[new_cluster_index] = new_cluster_uuid
                # 新聚类只有一条文本，所以这条文本的向量就是聚类中心
                self.cluster_centers.append(tfidf)

        # 第四步：将新文本的信息合并到全局状态中

        # 4.1 把预处理后的文本追加到语料库
        self.corpus.extend(processed_texts)

        # 4.2 把新的聚类UUID追加到聚类列表
        # 先确保 self.clusters 是普通 list（有时可能是 numpy array）
        clusters_list = (
            list(self.clusters)
            if isinstance(self.clusters, np.ndarray)
            else self.clusters
        )
        clusters_list.extend(new_clusters)
        self.clusters = clusters_list

        # 4.3 重新提取关键词
        # 因为有些聚类加入了新文本，关键词可能会变化
        self._extract_keywords_per_cluster()

        return new_clusters

    def get_cluster_info(self) -> Dict[str, dict]:
        """
        获取所有聚类的摘要信息

        Returns:
            字典格式，例如：
            {
                "a3f8e2b1-...": {"count": 5, "keywords": ["信用卡", "办理", "申请"]},
                "b5c9d4a2-...": {"count": 3, "keywords": ["手机银行", "转账", "开通"]},
            }
        """
        cluster_info = defaultdict(dict)

        # Counter 统计每个UUID出现的次数（即每个聚类有多少条文本）
        # 例如 self.clusters = ["a3f8", "a3f8", "b5c9", "a3f8"]
        # → Counter({"a3f8": 3, "b5c9": 1})
        cluster_counts = dict(Counter(self.clusters))

        for cluster_uuid in cluster_counts:
            cluster_info[cluster_uuid] = {
                "count": cluster_counts[cluster_uuid],           # 文本数量
                "keywords": self.keywords_per_cluster.get(cluster_uuid, []),  # 关键词
            }

        return dict(cluster_info)


# ============================================================================
# 第二部分：话题识别结果数据结构
# ============================================================================


@dataclass
class TopicResult:
    """
    话题识别结果

    描述一次话题识别的完整输出，供 Agent 消费。

    Attributes:
        topic_id: 话题的唯一标识（聚类UUID）
        keywords: 该话题的代表性关键词列表
        confidence: 匹配置信度（0~1，即余弦相似度值）
        is_new_topic: 是否为新发现的话题（未匹配到已有聚类）
        topic_doc_count: 该话题下已有的文档数量
        similar_topics: 相似话题列表（按相似度降序，包含 top-N 个）
    """

    topic_id: str
    keywords: List[str]
    confidence: float
    is_new_topic: bool
    topic_doc_count: int
    similar_topics: List[Dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        """转换为字典（方便 JSON 序列化）"""
        return {
            "topic_id": self.topic_id,
            "keywords": self.keywords,
            "confidence": round(self.confidence, 4),
            "is_new_topic": self.is_new_topic,
            "topic_doc_count": self.topic_doc_count,
            "similar_topics": self.similar_topics,
        }


# ============================================================================
# 第三部分：话题识别服务（面向 Agent 的核心类）
# ============================================================================


class TopicIdentifier:
    """
    话题识别服务

    职责：
    1. 封装 TextClusteringSystem，对外提供简洁的话题识别接口
    2. 持久化管理：save/load 模型状态（使用 joblib）
    3. 生成结构化的话题识别结果（TopicResult）
    4. 生成 Agent 可消费的 prompt 上下文（核心能力）

    使用流程：
    ┌─────────────────────────────────────────────────────────────────┐
    │  首次训练：                                                      │
    │    identifier = TopicIdentifier(n_clusters=5)                   │
    │    identifier.train(历史文本列表)                                 │
    │    identifier.save("model.pkl")                                 │
    │                                                                 │
    │  服务运行时（Agent 前置调用）：                                     │
    │    identifier = TopicIdentifier.load("model.pkl")               │
    │    result = identifier.identify("用户输入的问题")                  │
    │    prompt_context = identifier.build_agent_context(result)       │
    │    # 将 prompt_context 注入 Agent 的 system prompt 或 user prompt │
    └─────────────────────────────────────────────────────────────────┘
    """

    def __init__(
        self,
        n_clusters: int = 5,
        threshold: float = 0.3,
        stopwords_path: Optional[str] = None,
        model_path: Optional[str] = None,
    ):
        """
        初始化话题识别服务

        Args:
            n_clusters: 初始聚类数量
            threshold: 话题匹配的相似度阈值（低于此值视为新话题）
            stopwords_path: 停用词文件路径
            model_path: 模型持久化文件路径（用于自动保存）
        """
        self.threshold = threshold
        self.model_path = model_path
        self.clustering = TextClusteringSystem(
            stopwords_path=stopwords_path, n_clusters=n_clusters
        )
        # 记录每个聚类对应的原始文本（用于生成更丰富的话题描述）
        self.cluster_documents: Dict[str, List[str]] = {}
        # 训练时间戳
        self.trained_at: Optional[str] = None

    # -------------------------------------------------------------------------
    # 训练与持久化
    # -------------------------------------------------------------------------

    def train(self, texts: List[str]) -> Dict[str, dict]:
        """
        使用历史文本训练聚类模型

        Args:
            texts: 历史文本列表（如客服历史问题）

        Returns:
            所有聚类的摘要信息
        """
        logger.info(f"开始训练话题模型，文本数量: {len(texts)}")

        # 执行聚类
        clusters = self.clustering.fit(texts)

        # 记录每个聚类包含的原始文本
        self.cluster_documents = defaultdict(list)
        for text, cluster_uuid in zip(texts, clusters):
            self.cluster_documents[cluster_uuid].append(text)

        self.trained_at = datetime.now().isoformat()

        cluster_info = self.clustering.get_cluster_info()
        logger.info(f"训练完成，生成 {len(cluster_info)} 个话题聚类")

        # 如果指定了模型路径，自动保存
        if self.model_path:
            self.save(self.model_path)

        return cluster_info

    def save(self, path: str):
        """
        持久化模型到文件

        保存内容：
        - vectorizer: TF-IDF 向量化器（必须保存，predict 时需要同一词表）
        - cluster_centers: 聚类中心向量（predict 时用于计算相似度）
        - UUID映射关系、关键词、语料库等状态
        - cluster_documents: 原始文本归属记录

        Args:
            path: 保存文件路径（推荐使用 .pkl 后缀）
        """
        state = {
            # ---- 聚类引擎核心状态 ----
            "vectorizer": self.clustering.vectorizer,
            "cluster_centers": self.clustering.cluster_centers,
            "clusters": self.clustering.clusters,
            "cluster_index_to_uuid": self.clustering.cluster_index_to_uuid,
            "cluster_uuid_to_index": self.clustering.cluster_uuid_to_index,
            "corpus": self.clustering.corpus,
            "tfidf_matrix": self.clustering.tfidf_matrix,
            "keywords_per_cluster": self.clustering.keywords_per_cluster,
            "stopwords": self.clustering.stopwords,
            # ---- 话题识别服务状态 ----
            "threshold": self.threshold,
            "cluster_documents": dict(self.cluster_documents),
            "trained_at": self.trained_at,
        }
        joblib.dump(state, path)
        logger.info(f"模型已保存到: {path}")

    @classmethod
    def load(cls, path: str) -> "TopicIdentifier":
        """
        从文件加载已持久化的模型

        Args:
            path: 模型文件路径

        Returns:
            恢复后的 TopicIdentifier 实例
        """
        if not os.path.exists(path):
            raise FileNotFoundError(f"模型文件不存在: {path}")

        state = joblib.load(path)
        logger.info(f"从 {path} 加载模型")

        # 创建新实例并恢复状态
        instance = cls.__new__(cls)
        instance.threshold = state["threshold"]
        instance.model_path = path
        instance.cluster_documents = defaultdict(list, state["cluster_documents"])
        instance.trained_at = state["trained_at"]

        # 恢复聚类引擎状态
        instance.clustering = TextClusteringSystem.__new__(TextClusteringSystem)
        instance.clustering.vectorizer = state["vectorizer"]
        instance.clustering.cluster_centers = state["cluster_centers"]
        instance.clustering.clusters = state["clusters"]
        instance.clustering.cluster_index_to_uuid = state["cluster_index_to_uuid"]
        instance.clustering.cluster_uuid_to_index = state["cluster_uuid_to_index"]
        instance.clustering.corpus = state["corpus"]
        instance.clustering.tfidf_matrix = state["tfidf_matrix"]
        instance.clustering.keywords_per_cluster = state["keywords_per_cluster"]
        instance.clustering.stopwords = state["stopwords"]

        cluster_count = len(set(instance.clustering.clusters))
        doc_count = len(instance.clustering.corpus)
        logger.info(f"模型加载完成: {cluster_count} 个话题, {doc_count} 条文档")

        return instance

    # -------------------------------------------------------------------------
    # 话题识别（核心方法 - 供 Agent 前置调用）
    # -------------------------------------------------------------------------

    def identify(self, text: str) -> TopicResult:
        """
        识别单条文本的话题

        这是供 Agent 调用的核心方法。输入用户的问题，返回话题识别结果。

        处理流程：
        1. 文本预处理 + TF-IDF 向量化
        2. 计算与所有聚类中心的余弦相似度
        3. 如果最高相似度 ≥ 阈值 → 归入已有话题
        4. 如果最高相似度 < 阈值 → 标记为新话题
        5. 返回结构化的 TopicResult

        Args:
            text: 用户输入的文本

        Returns:
            TopicResult 话题识别结果
        """
        # 预处理 + 向量化
        processed = self.clustering._preprocess_text(text)
        tfidf_vector = self.clustering.vectorizer.transform([processed]).toarray()[0]

        # 获取所有聚类UUID（按索引顺序，与 cluster_centers 对应）
        sorted_uuids = sorted(
            set(self.clustering.clusters),
            key=lambda u: self.clustering.cluster_uuid_to_index.get(
                u, float("inf")
            ),
        )

        # 计算与每个聚类中心的余弦相似度
        similarities = []
        for i, center in enumerate(self.clustering.cluster_centers):
            sim = cosine_similarity([tfidf_vector], [center])[0][0]
            similarities.append(
                {
                    "topic_id": sorted_uuids[i],
                    "similarity": float(sim),
                    "keywords": self.clustering.keywords_per_cluster.get(
                        sorted_uuids[i], []
                    ),
                }
            )

        # 按相似度降序排列
        similarities.sort(key=lambda x: x["similarity"], reverse=True)

        best_match = similarities[0]
        best_sim = best_match["similarity"]
        best_uuid = best_match["topic_id"]

        # 判断是否为新话题
        is_new = best_sim < self.threshold

        # 获取话题文档数
        cluster_counts = dict(Counter(self.clustering.clusters))
        doc_count = cluster_counts.get(best_uuid, 0) if not is_new else 0

        # 构建相似话题列表（排除最佳匹配本身，取 top 3）
        similar_topics = [
            {
                "topic_id": s["topic_id"],
                "keywords": s["keywords"],
                "similarity": round(s["similarity"], 4),
            }
            for s in similarities[1:4]  # top 2~4
        ]

        result = TopicResult(
            topic_id=best_uuid if not is_new else f"new_{uuid.uuid4()}",
            keywords=best_match["keywords"] if not is_new else [],
            confidence=best_sim,
            is_new_topic=is_new,
            topic_doc_count=doc_count,
            similar_topics=similar_topics,
        )

        logger.info(
            f"话题识别完成: text='{text[:30]}...' "
            f"topic_id={result.topic_id[:12]}... "
            f"confidence={result.confidence:.4f} "
            f"is_new={result.is_new_topic}"
        )

        return result

    def identify_and_learn(self, text: str) -> TopicResult:
        """
        识别话题并学习（将新文本纳入聚类模型）

        与 identify() 的区别：
        - identify() 只读，不修改模型状态
        - identify_and_learn() 会将文本加入聚类，更新中心向量

        适用场景：在线学习，每次用户提问都积累到模型中

        Args:
            text: 用户输入的文本

        Returns:
            TopicResult 话题识别结果
        """
        # 先识别
        result = self.identify(text)

        # 再学习（将文本纳入聚类）
        new_cluster_ids = self.clustering.predict([text], threshold=self.threshold)
        actual_cluster_id = new_cluster_ids[0]

        # 记录原始文本归属
        self.cluster_documents[actual_cluster_id].append(text)

        # 更新 result 中的 topic_id 为实际分配的聚类
        result.topic_id = actual_cluster_id

        # 自动保存（如果设置了 model_path）
        if self.model_path:
            self.save(self.model_path)

        return result

    def batch_identify(self, texts: List[str]) -> List[TopicResult]:
        """
        批量话题识别

        Args:
            texts: 文本列表

        Returns:
            TopicResult 列表
        """
        return [self.identify(text) for text in texts]

    # -------------------------------------------------------------------------
    # Agent 集成方法（生成 prompt 上下文）
    # -------------------------------------------------------------------------

    def build_agent_context(self, result: TopicResult) -> str:
        """
        根据话题识别结果，生成注入 Agent prompt 的上下文文本

        这是连接聚类系统和 Agent 的桥梁。将话题信息转化为自然语言描述，
        让 Agent（大语言模型）能理解当前用户的话题域，从而缩小意图识别范围。

        Args:
            result: 话题识别结果

        Returns:
            可直接拼接到 Agent prompt 中的上下文字符串

        使用示例：
            result = identifier.identify("如何办理信用卡？")
            context = identifier.build_agent_context(result)
            # 将 context 注入到 Agent 的 prompt 中：
            # agent_prompt = f"{context}\n\n请根据以上话题背景，分析用户意图..."
        """
        lines = []

        lines.append("=" * 40)
        lines.append("【话题识别前置分析结果】")
        lines.append("=" * 40)

        if result.is_new_topic:
            # ---- 新话题场景 ----
            lines.append(f"⚠️ 话题匹配状态：未匹配到已知话题（置信度: {result.confidence:.2%}）")
            lines.append("说明：该用户问题不属于已有的任何话题分类，可能是全新的咨询方向。")
            lines.append("建议：请基于通用理解进行意图分析，不要局限于现有场景列表。")
        else:
            # ---- 已知话题场景 ----
            lines.append(f"✅ 话题匹配状态：已匹配（置信度: {result.confidence:.2%}）")
            lines.append(f"话题关键词：{', '.join(result.keywords)}")
            lines.append(f"该话题历史咨询量：{result.topic_doc_count} 条")

            # 展示该话题下的历史问题样本（帮助 Agent 理解话题范围）
            sample_docs = self.cluster_documents.get(result.topic_id, [])
            if sample_docs:
                lines.append(f"该话题下的历史相似问题（展示前5条）：")
                for i, doc in enumerate(sample_docs[:5], 1):
                    lines.append(f"  {i}. {doc}")

        # 展示相似话题（帮助 Agent 了解可能的相关方向）
        if result.similar_topics:
            lines.append("")
            lines.append("其他相关话题：")
            for st in result.similar_topics:
                kw = ", ".join(st["keywords"]) if st["keywords"] else "暂无关键词"
                lines.append(f"  - [{kw}]（相似度: {st['similarity']:.2%}）")

        lines.append("=" * 40)

        return "\n".join(lines)

    def build_agent_context_json(self, result: TopicResult) -> dict:
        """
        生成 JSON 格式的 Agent 上下文（适合结构化 prompt 或 function calling）

        与 build_agent_context() 的区别：
        - build_agent_context() 返回自然语言文本，适合拼接到 prompt 中
        - build_agent_context_json() 返回结构化字典，适合作为 tool/function 参数

        Args:
            result: 话题识别结果

        Returns:
            结构化字典
        """
        context = {
            "topic_analysis": {
                "matched": not result.is_new_topic,
                "confidence": round(result.confidence, 4),
                "topic_id": result.topic_id,
                "keywords": result.keywords,
                "doc_count": result.topic_doc_count,
                "sample_questions": self.cluster_documents.get(
                    result.topic_id, []
                )[:5],
            },
            "related_topics": result.similar_topics,
        }
        return context

    # -------------------------------------------------------------------------
    # 辅助方法
    # -------------------------------------------------------------------------

    def get_all_topics_summary(self) -> List[dict]:
        """
        获取所有话题的摘要列表

        Returns:
            话题摘要列表，每项包含 topic_id、keywords、doc_count
        """
        cluster_info = self.clustering.get_cluster_info()
        summary = []
        for cluster_uuid, info in cluster_info.items():
            summary.append(
                {
                    "topic_id": cluster_uuid,
                    "keywords": info["keywords"],
                    "doc_count": info["count"],
                    "sample_questions": self.cluster_documents.get(
                        cluster_uuid, []
                    )[:3],
                }
            )
        # 按文档数降序排列
        summary.sort(key=lambda x: x["doc_count"], reverse=True)
        return summary


# ============================================================================
# 第四部分：使用示例
# ============================================================================


if __name__ == "__main__":

    # =========================================================================
    # 示例 1：首次训练 + 持久化保存
    # =========================================================================
    print("\n" + "=" * 60)
    print("示例 1：首次训练话题模型")
    print("=" * 60)

    # 模拟历史用户咨询数据（实际中从数据库读取）
    training_texts = [
        "如何办理信用卡？需要什么条件？",
        "信用卡申请流程是什么样的？",
        "我的信用卡额度可以提高吗？",
        "信用卡还款日期是什么时候？",
        "如何查询信用卡账单？",
        "手机银行转账需要手续费吗？",
        "手机银行怎么开通？",
        "手机银行安全吗？有什么保障措施？",
        "理财产品有哪些？风险如何？",
        "推荐一些稳健的理财产品",
        "基金和股票有什么区别？",
        "如何选择适合自己的基金？",
    ]

    # 创建话题识别器（3 个初始聚类，相似度阈值 0.3）
    identifier = TopicIdentifier(
        n_clusters=3,
        threshold=0.3,
        model_path="topic_model.pkl",  # 设置自动保存路径
    )

    # 训练
    cluster_info = identifier.train(training_texts)
    print("\n话题聚类结果：")
    for topic_id, info in cluster_info.items():
        print(f"  话题 {topic_id[:8]}...: {info['count']}条, 关键词: {', '.join(info['keywords'])}")

    # =========================================================================
    # 示例 2：加载模型 + 话题识别（模拟 Agent 前置调用）
    # =========================================================================
    print("\n" + "=" * 60)
    print("示例 2：话题识别 + Agent 上下文生成")
    print("=" * 60)

    # 模拟服务重启后加载模型
    loaded_identifier = TopicIdentifier.load("topic_model.pkl")

    # 模拟用户提问
    test_questions = [
        "信用卡逾期会有什么影响？",  # 应匹配到信用卡话题
        "手机银行可以交水电费吗？",  # 应匹配到手机银行话题
        "什么是指数基金？适合新手吗？",  # 应匹配到理财/基金话题
        "今天天气怎么样？",  # 可能是新话题（与银行业务无关）
    ]

    for question in test_questions:
        print(f"\n{'─' * 50}")
        print(f"用户提问: {question}")
        print(f"{'─' * 50}")

        # ---- 第一步：话题识别（Agent 前置操作）----
        result = loaded_identifier.identify(question)
        print(f"识别结果: 话题={result.topic_id[:12]}... "
              f"置信度={result.confidence:.2%} "
              f"新话题={result.is_new_topic}")

        # ---- 第二步：生成 Agent 上下文 ----
        agent_context = loaded_identifier.build_agent_context(result)
        print(f"\n注入 Agent 的上下文:\n{agent_context}")

    # =========================================================================
    # 示例 3：展示如何在 Agent 的 prompt 中使用
    # =========================================================================
    print("\n" + "=" * 60)
    print("示例 3：完整的 Agent Prompt 组装示例")
    print("=" * 60)

    user_input = "如何办理信用卡？需要什么条件？"
    result = loaded_identifier.identify(user_input)
    topic_context = loaded_identifier.build_agent_context(result)

    # 模拟组装完整的 Agent Prompt
    full_prompt = f"""
你是一个智能客服助手。请根据以下信息分析用户的具体意图，并给出准确的回复。

{topic_context}

用户问题: {user_input}

请你：
1. 结合上面的话题分析结果，判断用户的具体意图（如：办卡、提额、还款、转账等）
2. 如果能匹配到具体意图，返回意图类型和置信度
3. 如果用户问题模糊，给出澄清引导
"""
    print(full_prompt)

    # =========================================================================
    # 示例 4：在线学习模式
    # =========================================================================
    print("\n" + "=" * 60)
    print("示例 4：在线学习模式（identify_and_learn）")
    print("=" * 60)

    new_questions = [
        "信用卡年费怎么减免？",
        "银行的定期存款利率是多少？",  # 新话题
    ]

    for q in new_questions:
        result = loaded_identifier.identify_and_learn(q)
        print(f"  问题: {q}")
        print(f"  → 话题: {result.topic_id[:12]}... "
              f"置信度: {result.confidence:.2%} "
              f"新话题: {result.is_new_topic}")

    # 显示更新后的话题摘要
    print("\n更新后的话题摘要：")
    for topic in loaded_identifier.get_all_topics_summary():
        print(f"  话题 {topic['topic_id'][:8]}...: "
              f"{topic['doc_count']}条, "
              f"关键词: {', '.join(topic['keywords'])}")

    # 清理临时模型文件
    if os.path.exists("topic_model.pkl"):
        os.remove("topic_model.pkl")
        print("\n已清理临时模型文件")
