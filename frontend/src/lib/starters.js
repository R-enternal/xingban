// 空对话页的“从这里开始”：按场景分类，每个分类给几个可以直接点着发送的例子。
// 分类数保持 4 个（未成年人一次能记住的选项是 3–5 个），每个分类 3 个例子，不多不少。
export const STARTERS = {
  child: [
    {
      key: 'story',
      tone: 'coral',
      icon: 'book',
      title: '听个故事',
      hint: '童话、冒险、睡前故事',
      prompts: ['给我讲一个关于月亮的故事', '讲一个小恐龙去冒险的故事', '编一个能让我笑的笑话'],
    },
    {
      key: 'learn',
      tone: 'sky',
      icon: 'calculator',
      title: '弄懂一个知识',
      hint: '数学、科学、语文',
      prompts: ['二分之一表示什么？', '为什么天是蓝的？', '这道数学题怎么做？'],
    },
    {
      key: 'feel',
      tone: 'lilac',
      icon: 'heart',
      title: '聊聊心情',
      hint: '开心、委屈、紧张',
      prompts: ['我今天考试没考好', '我和好朋友吵架了', '明天要比赛，我好紧张'],
    },
    {
      key: 'play',
      tone: 'mint',
      icon: 'sparkles',
      title: '玩点有意思的',
      hint: '猜谜、成语、开脑洞',
      prompts: ['我们玩猜谜语吧，你出题', '给我出三道脑筋急转弯', '如果你能变成动物，你想变什么？'],
    },
  ],
  teen: [
    {
      key: 'learn',
      tone: 'sky',
      icon: 'calculator',
      title: '搞懂一个知识点',
      hint: '数学、物理、函数',
      prompts: ['解释一下函数是什么', '1/2 + 1/3 怎么算？', '为什么月有阴晴圆缺？'],
    },
    {
      key: 'story',
      tone: 'coral',
      icon: 'pen-line',
      title: '来点灵感',
      hint: '故事、写作、创意',
      prompts: ['给我讲个故事', '帮我想一个作文的开头', '写一句关于夏天的诗'],
    },
    {
      key: 'feel',
      tone: 'lilac',
      icon: 'heart',
      title: '聊聊最近的事',
      hint: '压力、烦恼、开心',
      prompts: ['我今天考试没考好', '最近作业太多，有点累', '明天要演讲，怎么才能不紧张？'],
    },
    {
      key: 'plan',
      tone: 'mint',
      icon: 'rocket',
      title: '做个计划',
      hint: '复习、目标、习惯',
      prompts: ['帮我定一个期末复习计划', '怎样坚持每天背单词？', '怎么安排周末的时间？'],
    },
  ],
};

// 欢迎区里“看看星伴会怎么回答”的示例对话，按模式给不同深度的说法。
export const SAMPLES = {
  child: {
    question: '二分之一表示什么？',
    answer: '想象把一张纸平均分成两份，每份一样大。其中的一份，就是二分之一。如果每份大小不同，还能这样表示吗？',
  },
  teen: {
    question: '函数是什么？',
    answer: '可以先把函数想成一台“加工机器”：放进去一个数，按固定的规则加工，出来另一个数。想想看：你身边还有什么是“一个值对应另一个值”的？',
  },
};
