/** @odoo-module **/
import { Component, onMounted, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
class DocumentDashboardManager extends Component {
  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.notification = useService("notification");
    this.state = useState({
      kpis: {},
      charts: {},
      activities: {},
      loading: true,
    });
    // Store chart instances to properly destroy them
    this.chartInstances = {};
    onWillStart(async () => {
      await this.loadDashboardData();
    });
    onMounted(() => {
      // Add small delay to ensure DOM is fully rendered
      setTimeout(() => {
        this.renderAllCharts();
      }, 100);
    });
  }
  async loadDashboardData() {
    try {
      this.state.loading = true;
      const data = await this.orm.call(
        "document.dashboard",
        "get_dashboard_data",
        [],
      );
      console.log(data.kpis);
      this.state.kpis = data.kpis;
      this.state.charts = data.charts;
      this.state.activities = data.activities;
    } catch (error) {
      console.error("Dashboard data loading error:", error);
      this.notification.add("Failed to load dashboard data", {
        type: "danger",
      });
    } finally {
      this.state.loading = false;
      // Re-render charts with new data after a short delay
      setTimeout(() => {
        this.renderAllCharts();
      }, 100);
    }
  }
  renderAllCharts() {
    // Destroy existing charts to prevent memory leaks
    this.destroyAllCharts();
    // Render new charts
    this._renderDocumentDistributionChart();
    this._renderBorrowingTrendChart();
  }
  destroyAllCharts() {
    Object.values(this.chartInstances).forEach((chart) => {
      if (chart && typeof chart.destroy === "function") {
        chart.destroy();
      }
    });
    this.chartInstances = {};
  }
  _renderDocumentDistributionChart() {
    const ctx = document.getElementById("documentStatusChart");
    const data = this.state.charts.warehouse_distribution;
    if (!ctx || !data || !window.Chart) {
      console.warn(
        "Chart.js not loaded or no data available for document distribution",
      );
      return;
    }
    try {
      // Prepare data and sort in descending order
      const chartData = data
        .map((d) => ({
          label: d.current_warehouse_id[1] || "Unknown",
          count: d.current_warehouse_id_count || 0,
        }))
        .sort((a, b) => b.count - a.count);
      const labels = chartData.map((d) => d.label);
      const counts = chartData.map((d) => d.count);
      this.chartInstances.documentStatus = new Chart(ctx, {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              label: "Documents per Warehouse",
              data: counts,
              backgroundColor: [
                "rgba(46, 40, 5, 1)",
                "rgba(46, 40, 5, 0.85)",
                "rgba(46, 40, 5, 0.7)",
                "rgba(46, 40, 5, 0.55)",
                "rgba(46, 40, 5, 0.40)",
                "rgba(46, 40, 5, 0.25)",
              ],
              borderColor: [
                "rgba(46, 40, 5, 1)",
                "rgba(46, 40, 5, 0.85)",
                "rgba(46, 40, 5, 0.7)",
                "rgba(46, 40, 5, 0.55)",
                "rgba(46, 40, 5, 0.40)",
                "rgba(46, 40, 5, 0.25)",
              ],
              borderWidth: 1,
              borderRadius: 4,
              borderSkipped: false,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: {
              title: { display: true, text: "Warehouse" },
              grid: { display: false },
            },
            y: {
              title: { display: true, text: "Document Count" },
              beginAtZero: true,
              ticks: { stepSize: 1 },
            },
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              callbacks: {
                label: function (context) {
                  return `${context.parsed.y} documents`;
                },
              },
            },
          },
        },
      });
    } catch (error) {
      console.error("Error rendering document distribution chart:", error);
    }
  }
  _renderBorrowingTrendChart() {
    const ctx = document.getElementById("borrowingTrendChart");
    const data = this.state.charts.borrowing_trend;
    if (!ctx || !data || !window.Chart) {
      console.warn(
        "Chart.js not loaded or no data available for borrowing trend",
      );
      return;
    }
    try {
      const labels = data.map(
        (d) => this.formatMonthLabel(d.month) || "Unknown",
      );
      const counts = data.map((d) => d.count || 0);
      this.chartInstances.borrowingTrend = new Chart(ctx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "Borrowings",
              data: counts,
              fill: false,
              borderColor: "#584709",
              backgroundColor: "#584709",
              tension: 0.4,
              pointRadius: 4,
              pointHoverRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: {
              title: { display: true, text: "Month" },
              grid: { display: false },
            },
            y: {
              title: { display: true, text: "Count" },
              beginAtZero: true,
              ticks: { stepSize: 1 },
            },
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              mode: "index",
              intersect: false,
            },
          },
          interaction: {
            mode: "nearest",
            axis: "x",
            intersect: false,
          },
        },
      });
    } catch (error) {
      console.error("Error rendering borrowing trend chart:", error);
    }
  }
  formatMonthLabel(monthString) {
    if (!monthString) return "";
    // Handle format like "2025-07" and convert to "July 2025"
    if (monthString.match(/^\d{4}-\d{2}$/)) {
      const [year, month] = monthString.split("-");
      const monthNames = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
      ];
      const monthIndex = parseInt(month, 10) - 1;
      return `${monthNames[monthIndex]} ${year}`;
    }
    return monthString;
  }
  async refreshDashboard() {
    await this.loadDashboardData();
    this.notification.add("Dashboard refreshed", { type: "success" });
  }
  async viewAllDocuments() {
    return this.action.doAction(
      "document_management_system.action_document_document_company_manager",
    );
  }
  async viewBorrowedDocuments() {
    return this.action.doAction(
      "document_management_system.action_document_borrowing_company_manager",
    );
  }
  async viewInvoices() {
    return this.action.doAction("account.action_move_out_invoice_type");
  }
  async viewActiveTransfers() {
    return this.action.doAction(
      "document_management_system.action_document_transfer_company_manager",
    );
  }
  async createNewBorrowing() {
    this.action.doAction(
      "document_management_system.action_document_borrowing_form_only",
    );
  }
  async createNewTransfer() {
    this.action.doAction(
      "document_management_system.action_document_transfer_form_only",
    );
  }
  async viewDocument(documentId) {
    if (!Number.isInteger(documentId)) {
      this.notification.add("Invalid document ID", { type: "danger" });
      return;
    }
    return this.action.doAction({
      type: "ir.actions.act_window",
      name: "Document",
      res_model: "document.document",
      views: [[false, "form"]],
      res_id: documentId,
      target: "current",
    });
  }
  async viewBorrowing(borrowingId) {
    if (!Number.isInteger(borrowingId)) {
      this.notification.add("Invalid borrowing ID", { type: "danger" });
      return;
    }
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: "document.borrowing",
      name: "Borrowing Detail",
      views: [[false, "form"]],
      res_id: borrowingId,
      target: "current",
    });
  }
  async viewTransfer(transferId) {
    if (!Number.isInteger(transferId)) {
      this.notification.add("Invalid transfer ID", { type: "danger" });
      return;
    }
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: "document.transfer",
      name: "Transfer Detail",
      views: [[false, "form"]],
      res_id: transferId,
      target: "current",
    });
  }
  formatDate(dateString) {
    if (!dateString) return "";
    try {
      const date = new Date(dateString);
      return date.toLocaleDateString();
    } catch (error) {
      return dateString;
    }
  }
  getStatusColor(status) {
    const colors = {
      available: "success",
      borrowed: "warning",
      overdue: "danger",
      in_progress: "info",
      completed: "success",
      draft: "secondary",
      active: "primary",
      done: "success",
      cancelled: "danger",
    };
    return colors[status] || "secondary";
  }
  getProgressPercentage(current, total) {
    if (total === 0) return 0;
    return Math.round((current / total) * 100);
  }
  formatAbbreviationID(num) {
    if (num >= 1_000_000_000) {
      return (num / 1_000_000_000).toFixed(1).replace(/\.0$/, "") + "m"; // Miliar
    }
    if (num >= 1_000_000) {
      return (num / 1_000_000).toFixed(1).replace(/\.0$/, "") + "jt"; // Juta
    }
    if (num >= 1_000) {
      return (num / 1_000).toFixed(1).replace(/\.0$/, "") + "k"; // Ribu
    }
    return num.toString();
  }
}
DocumentDashboardManager.template = "document_management.DashboardTemplate";
registry
  .category("actions")
  .add("document_dashboard_manager", DocumentDashboardManager);
