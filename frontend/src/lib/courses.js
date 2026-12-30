export const courses = {
  fractions: { name: '异分母加法', short: '分数', subject: '数学', label: '填整数或分数', intro: '把不同大小的份，变成一样大', example: '例如 2/3 + 1/4。把纸带分成 12 格，紫色占 8 格，绿色占 3 格，合起来就是 11/12。' },
  equations: { name: '一元一次方程', short: '方程', subject: '数学', label: '输入 x 的值', intro: '等号两边，做同样的事', example: '例如 3x + 1 = 7。两边同时减 1，得到 3x = 6。再同时除以 3，得到 x = 2。可以填整数或分数。' },
  grammar: { name: '英语时态', short: '时态', subject: '英语', label: '填写动词形式', intro: '先看时间，再看主语', example: 'He walks to school every day. 如果改成 yesterday，要用过去式 walked。根据括号中的动词填空。' },
  words: { name: '单词拼写', short: '拼写', subject: '英语', label: '写出英文单词', intro: '从记得的字母开始', example: '看中文写英文。先自己拼一次，卡住了可以看首字母提示。答错的词会进入错题本。' },
};
export const courseLink = course => ({path:'/practice',query:{course}});
