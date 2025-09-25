/** @odoo-module **/
import { Component, onMounted, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";

class DocumentDashboardCustomer extends Component {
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

        document.querySelectorAll(".kpi-value").forEach((el) => {
          this.autoResizeFont(el);
        });
      }, 100);
    });
  }

  autoResizeFont(el, maxFontSize = 30, minFontSize = 14) {
    if (!el) return;
    const parent = el.parentElement;
    if (!parent) return;

    let fontSize = maxFontSize;
    el.style.fontSize = fontSize + "px";
    el.style.whiteSpace = "nowrap";

    while (el.scrollWidth > parent.clientWidth && fontSize > minFontSize) {
      fontSize--;
      el.style.fontSize = fontSize + "px";
    }
  }

  async loadDashboardData() {
    try {
      this.state.loading = true;
      const data = await this.orm.call(
        "document.dashboard",
        "get_dashboard_data",
        []
      );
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
        "Chart.js not loaded or no data available for document distribution"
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

      // Generate colors for each segment
      const colors = [
        "rgba(46, 40, 5, 1)",
        "rgba(46, 40, 5, 0.55)",
        "rgba(46, 40, 5, 0.25)",
      ];

      // Extend colors if needed
      const backgroundColors = labels.map(
        (_, index) => colors[index % colors.length]
      );

      this.chartInstances.documentStatus = new Chart(ctx, {
        type: "pie", // Changed from "bar" to "pie"
        data: {
          labels,
          datasets: [
            {
              label: "Documents per Warehouse",
              data: counts,
              backgroundColor: backgroundColors,
              borderColor: labels.map(() => "#ffffff"),
              borderWidth: 2,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              display: true,
              position: "right", // Position legend on the right
              labels: {
                usePointStyle: true,
                padding: 20,
                generateLabels: function (chart) {
                  const data = chart.data;
                  if (data.labels.length && data.datasets.length) {
                    const total = data.datasets[0].data.reduce(
                      (sum, value) => sum + value,
                      0
                    );
                    return data.labels.map((label, i) => {
                      const value = data.datasets[0].data[i];
                      const percentage = ((value / total) * 100).toFixed(1);
                      return {
                        text: `${label} (${percentage}%)`,
                        fillStyle: data.datasets[0].backgroundColor[i],
                        strokeStyle: data.datasets[0].borderColor[i],
                        lineWidth: data.datasets[0].borderWidth,
                        pointStyle: "circle",
                        index: i,
                      };
                    });
                  }
                  return [];
                },
              },
            },
            tooltip: {
              callbacks: {
                label: function (context) {
                  const total = context.dataset.data.reduce(
                    (sum, value) => sum + value,
                    0
                  );
                  const percentage = ((context.parsed / total) * 100).toFixed(
                    1
                  );
                  return `${context.label}: ${context.parsed} documents (${percentage}%)`;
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
        "Chart.js not loaded or no data available for borrowing trend"
      );
      return;
    }
    try {
      const labels = data.map(
        (d) => this.formatMonthLabel(d.month) || "Unknown"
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
  async viewInvoices() {
    return this.action.doAction(
      "document_management_system.action_account_move_extension"
    );
  }
  async viewAllDocuments() {
    return this.action.doAction(
      "document_management_system.action_document_document_customer"
    );
  }
  async viewActiveTransfers() {
    return this.action.doAction(
      "document_management_system.action_document_transfer_customer",
      {
        additionalContext: {
          search_default_in_progress: 1,
        },
      }
    );
  }
  async viewBorrowedDocuments() {
    return this.action.doAction(
      "document_management_system.action_document_borrowing_customer",
      {
        additionalContext: {
          search_default_borrowed: 1,
        },
      }
    );
  }
  async viewOverdueDocuments() {
    return this.action.doAction(
      "document_management_system.action_document_borrowing_customer",
      {
        additionalContext: {
          search_default_overdue: 1,
        },
      }
    );
  }
  async createNewDocument() {
    this.action.doAction(
      "document_management_system.action_document_document_form_only"
    );
  }
  async createNewBorrowing() {
    this.action.doAction(
      "document_management_system.action_document_borrowing_form_only"
    );
  }
  async createNewTransfer() {
    this.action.doAction(
      "document_management_system.action_document_transfer_form_only"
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
DocumentDashboardCustomer.template = "document_customer.DashboardTemplate";
registry
  .category("actions")
  .add("document_dashboard_customer", DocumentDashboardCustomer);
