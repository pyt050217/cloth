function App() {
  return (
    <main>
      <h1>AI Wardrobe</h1>
      <p className="tagline">根据天气与活动，从你的衣橱推荐当日穿搭。</p>

      <section className="status">
        <h2>后端健康检查</h2>
        <p>
          这里将显示后端健康检查状态（占位说明）。后续前端会调用{' '}
          <code>/api/health</code> 判断后端是否在线。
        </p>
      </section>
    </main>
  )
}

export default App
