/* Standalone editable session format. Does not change .jypaper or .jygrade. */
(function (root) {
  "use strict";
  const FORMAT = "papercraft-reference-session";
  const VERSION = 1;
  const MAX_BYTES = 64 * 1024 * 1024;
  function object(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }
  function validateAnswers(answers, questions) {
    if (!object(answers)) throw new Error("工作台 answers 必须是对象");
    const byId = new Map(questions.map(q => [q.question_id, q]));
    const result = Object.create(null);
    for (const [id, answer] of Object.entries(answers)) {
      const question = byId.get(id);
      if (!question || !object(answer)) throw new Error("答案绑定的题目不存在或数据损坏");
      for (const field of ["choices", "accepted_answers", "assets", "rubric"])
        if (!Array.isArray(answer[field])) throw new Error(`答案 ${field} 必须是数组`);
      if (typeof answer.text !== "string" || typeof answer.teacher_confirmed !== "boolean")
        throw new Error("答案文本或确认状态损坏");
      if (!answer.choices.every(v => typeof v === "string" && question.options.includes(v)) ||
          new Set(answer.choices).size !== answer.choices.length ||
          (question.kind !== "multi" && answer.choices.length > 1))
        throw new Error("正确选项无效");
      if (!answer.accepted_answers.every(v => typeof v === "string")) throw new Error("可接受答案损坏");
      for (const point of answer.rubric) {
        if (!object(point) || typeof point.description !== "string" || !Number.isFinite(point.score) || point.score < 0)
          throw new Error("评分点损坏");
      }
      for (const asset of answer.assets) {
        if (!object(asset) || typeof asset.name !== "string" ||
            !["image/png", "image/jpeg", "image/webp"].includes(asset.mime) ||
            typeof asset.data !== "string" ||
            !asset.data.startsWith(`data:${asset.mime};base64,`) ||
            !/^[A-Za-z0-9+/]+={0,2}$/.test(asset.data.split(",")[1]))
          throw new Error("图片数据损坏或格式不受支持");
        const c = asset.crop;
        if (!object(c) || ![c.x,c.y,c.w,c.h].every(Number.isFinite) ||
            c.x < 0 || c.y < 0 || c.w <= 0 || c.h <= 0 || c.x+c.w > 1.000001 || c.y+c.h > 1.000001)
          throw new Error("图片裁剪区域无效");
      }
      result[id] = JSON.parse(JSON.stringify(answer));
    }
    return result;
  }
  function decode(text, parseQuestions) {
    if (new TextEncoder().encode(text).length > MAX_BYTES) throw new Error("工作台文件不能超过 64 MB");
    const data = JSON.parse(text.replace(/^\uFEFF/, ""));
    if (!object(data) || data.format !== FORMAT || data.schema_version !== VERSION)
      throw new Error("不是受支持的工作台文件（格式版本 1）");
    if (!object(data.project) || (data.project.schema_version || "1.0") !== "1.0")
      throw new Error("答题卡项目格式不受支持");
    const questions = parseQuestions(data.project);
    const answers = validateAnswers(data.answers, questions);
    return {project: data.project, questions, answers};
  }
  function encode(project, answers, questions) {
    const text = JSON.stringify({format: FORMAT, schema_version: VERSION,
      project, answers: validateAnswers(answers, questions)}, null, 2);
    if (new TextEncoder().encode(text).length > MAX_BYTES) throw new Error("工作台文件不能超过 64 MB");
    return text;
  }
  const api = {decode, encode, validateAnswers, MAX_BYTES};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ReferenceSession = api;
})(globalThis);
