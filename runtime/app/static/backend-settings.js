/* Read the application's API connection status. */
(() => {
  const message = () => document.getElementById('backendConnectionState');
  async function read(path) {
    const response = await fetch(path), data = await response.json();
    if (!response.ok) throw new Error(data.error || '无法连接数据后端');
    return data;
  }
  window.loadBackendSettings = async () => {
    try {
      const data = await read('/api/data-backend/status');
      message().textContent = (data.status === 'CONNECTED' ? '已连接：' : '未连接：') + (data.base_url || '尚未配置后端地址');
    } catch (error) { message().textContent = error.message; }
  };
})();
