/** @odoo-module **/
import {
  Component,
  useState,
  onWillStart,
  onMounted,
  onWillUnmount,
} from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadJS } from "@web/core/assets";

export class WarehouseDashboardManager extends Component {
  static template = "document_management.WarehouseDashboardTemplate";

  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.dialog = useService("dialog");
    this.notification = useService("notification");

    this.state = useState({
      loading: true,
      warehouses: [],
      selectedWarehouse: null,
      currentWarehouse: null,
      kpis: {
        total_documents: 0,
        available_documents: 0,
        borrowed_documents: 0,
        overdue_documents: 0,
        incoming_transfers: 0,
        outgoing_transfers: 0,
        total_boxes: 0, // Added missing field from template
      },
      activities: {
        pending_transfers: [],
        active_borrowings: [],
        recent_activities: [],
        recent_transfers: [],
        recent_borrowings: [],
        recent_documents: [],
      },
      charts: {
        document_categories: [],
        warehouse_utilization: [],
        transfer_activity: [],
        warehouse_distribution: [],
        borrowing_trend: [],
      },
    });

    // Chart instances stored for destruction
    this.storageUtilizationChart = null;
    this.transferActivityChart = null;
    this.chartJSLoaded = false;

    onWillStart(async () => {
      await this.loadWarehouses();
      await this.loadDashboardData();
    });

    onMounted(async () => {
      if (!this.chartJSLoaded) {
        try {
          await loadJS("/web/static/lib/Chart/Chart.js");
          this.chartJSLoaded = true;
        } catch (error) {
          console.error("Failed to load Chart.js:", error);
        }
      }
      // Initial chart setup after JS is loaded and initial data is present
      this.scheduleChartInitialization();
    });

    onWillUnmount(() => {
      // Clean up chart instances when component is removed
      this.destroyCharts();
    });
  }

  // --- Data Loading ---

  async loadWarehouses() {
    try {
      const warehouses = await this.orm.searchRead(
        "document.warehouse",
        [],
        ["id", "name", "code", "description", "address", "responsible_user_id"]
      );
      this.state.warehouses = warehouses || [];
    } catch (error) {
      console.error("Error loading warehouses:", error);
      if (this.notification) {
        this.notification.add("Error loading warehouses", { type: "danger" });
      }
    }
  }

  async loadDashboardData() {
    // Set loading state at the beginning
    this.state.loading = true;
    try {
      // Get general dashboard data
      const dashboardData = await this.orm.call(
        "document.dashboard",
        "get_dashboard_data",
        []
      );

      console.log("Dashboard data received:", dashboardData); // Debug log

      // Update state with general data - ensure we preserve existing structure
      this.state.kpis = {
        ...this.state.kpis,
        ...(dashboardData.kpis || {}),
      };
      this.state.activities = {
        ...this.state.activities,
        ...(dashboardData.activities || {}),
      };
      this.state.charts = {
        ...this.state.charts,
        ...(dashboardData.charts || {}),
      };

      console.log("Updated state KPIs:", this.state.kpis); // Debug log

      // If a specific warehouse is selected, fetch and overlay its specific data
      if (this.state.selectedWarehouse) {
        await this.loadWarehouseSpecificData();
      }
    } catch (error) {
      console.error("Error loading dashboard data:", error);
      if (this.notification) {
        this.notification.add("Error loading dashboard data", {
          type: "danger",
        });
      }
    } finally {
      // Ensure loading is turned off even if there's an error
      this.state.loading = false;
      // Schedule chart re-initialization after state update triggers a re-render
      this.scheduleChartInitialization();
    }
  }

  async loadWarehouseSpecificData() {
    if (!this.state.selectedWarehouse) return Promise.resolve();

    try {
      console.log(
        "Loading data for warehouse:",
        this.state.selectedWarehouse.name
      ); // Debug log

      // Fetch counts concurrently for better performance
      const [
        warehouseDocumentsResult,
        availableDocumentsResult,
        borrowedDocumentsResult,
        incomingTransfersResult,
        outgoingTransfersResult,
        totalBoxesResult, // Added missing boxes count
      ] = await Promise.all([
        this.orm.searchCount("document.document", [
          ["current_warehouse_id", "=", this.state.selectedWarehouse.id],
        ]),
        this.orm.searchCount("document.document", [
          ["current_warehouse_id", "=", this.state.selectedWarehouse.id],
          ["state", "=", "available"],
        ]),
        this.orm.searchCount("document.document", [
          ["current_warehouse_id", "=", this.state.selectedWarehouse.id],
          ["state", "in", ["partially_borrowed", "fully_borrowed"]],
        ]),
        this.orm.searchCount("document.transfer", [
          ["to_warehouse_id", "=", this.state.selectedWarehouse.id],
          ["state", "in", ["draft", "in_progress"]], // Fixed: use 'in' operator for multiple states
        ]),
        this.orm.searchCount("document.transfer", [
          ["from_warehouse_id", "=", this.state.selectedWarehouse.id],
          ["state", "in", ["draft", "in_progress"]], // Fixed: use 'in' operator for multiple states
        ]),
        // Assuming you have a boxes model - adjust as needed
        this.orm
          .searchCount("document.box", [
            ["warehouse_id", "=", this.state.selectedWarehouse.id],
          ])
          .catch(() => 0), // Fallback to 0 if model doesn't exist
      ]);

      console.log("Warehouse specific counts:", {
        total: warehouseDocumentsResult,
        available: availableDocumentsResult,
        borrowed: borrowedDocumentsResult,
        incoming: incomingTransfersResult,
        outgoing: outgoingTransfersResult,
      }); // Debug log

      // Update KPIs with warehouse-specific data
      this.state.kpis = {
        ...this.state.kpis,
        total_documents: warehouseDocumentsResult || 0,
        available_documents: availableDocumentsResult || 0,
        borrowed_documents: borrowedDocumentsResult || 0,
        incoming_transfers: incomingTransfersResult || 0,
        outgoing_transfers: outgoingTransfersResult || 0,
        total_boxes: totalBoxesResult || 0,
      };

      // Also load warehouse-specific activities
      await this.loadWarehouseSpecificActivities();
    } catch (error) {
      console.error("Error loading warehouse-specific data:", error);
      if (this.notification) {
        this.notification.add("Error loading warehouse data", {
          type: "danger",
        });
      }
    }
  }

  async loadWarehouseSpecificActivities() {
    if (!this.state.selectedWarehouse) return;

    try {
      const warehouseId = this.state.selectedWarehouse.id;

      // Load recent transfers for this warehouse
      const recentTransfers = await this.orm.searchRead(
        "document.transfer",
        [
          "|",
          ["from_warehouse_id", "=", warehouseId],
          ["to_warehouse_id", "=", warehouseId],
        ],
        [
          "id",
          "name",
          "from_warehouse_id",
          "to_warehouse_id",
          "state",
          "transfer_date",
        ],
        { limit: 10, order: "transfer_date desc" }
      );

      // Load recent borrowings for this warehouse
      const recentBorrowings = await this.orm
        .searchRead(
          "document.borrowing",
          [["document_id.current_warehouse_id", "=", warehouseId]],
          ["id", "document_id", "borrower_id", "return_date", "state"],
          { limit: 10, order: "borrow_date desc" }
        )
        .catch(() => []); // Fallback if borrowing model doesn't exist

      // Load recent documents for this warehouse
      const recentDocuments = await this.orm.searchRead(
        "document.document",
        [["current_warehouse_id", "=", warehouseId]],
        ["id", "name", "customer_id", "create_date", "state"],
        { limit: 10, order: "create_date desc" }
      );

      // Transform the data for display
      this.state.activities.recent_transfers = recentTransfers.map(
        (transfer) => ({
          ...transfer,
          from_warehouse: transfer.from_warehouse_id
            ? transfer.from_warehouse_id[1]
            : "Unknown",
          to_warehouse: transfer.to_warehouse_id
            ? transfer.to_warehouse_id[1]
            : "Unknown",
        })
      );

      this.state.activities.recent_borrowings = recentBorrowings.map(
        (borrowing) => ({
          ...borrowing,
          document: borrowing.document_id
            ? borrowing.document_id[1]
            : "Unknown",
          borrower: borrowing.borrower_id
            ? borrowing.borrower_id[1]
            : "Unknown",
          is_overdue: borrowing.return_date
            ? new Date(borrowing.return_date) < new Date()
            : false,
        })
      );

      this.state.activities.recent_documents = recentDocuments.map(
        (document) => ({
          ...document,
          customer: document.customer_id ? document.customer_id[1] : "Unknown",
          created_date: document.create_date,
        })
      );
    } catch (error) {
      console.error("Error loading warehouse-specific activities:", error);
    }
  }

  // --- User Actions ---

  async selectWarehouse(warehouse) {
    console.log("Selecting warehouse:", warehouse); // Debug log

    // Update state first
    this.state.selectedWarehouse = warehouse;
    this.state.currentWarehouse = warehouse;

    // Trigger data reload
    await this.loadDashboardData();

    console.log("Warehouse selection complete, state updated"); // Debug log
  }

  async refreshDashboard() {
    console.log("Refreshing dashboard..."); // Debug log
    await this.loadDashboardData();
    if (this.notification) {
      this.notification.add("Dashboard refreshed", { type: "success" });
    }
  }

  // --- Chart Handling ---

  scheduleChartInitialization() {
    // Use setTimeout to defer initialization until after the next render cycle
    setTimeout(() => {
      if (this.chartJSLoaded && typeof Chart !== "undefined") {
        this.initializeCharts();
      }
    }, 100); // Slightly longer delay to ensure DOM is updated
  }

  initializeCharts() {
    this.destroyCharts(); // Clean up any existing charts before creating new ones
    this.initStorageUtilizationChart();
    this.initTransferActivityChart();
  }

  destroyCharts() {
    if (this.storageUtilizationChart) {
      this.storageUtilizationChart.destroy();
      this.storageUtilizationChart = null;
    }
    if (this.transferActivityChart) {
      this.transferActivityChart.destroy();
      this.transferActivityChart = null;
    }
  }

  initStorageUtilizationChart() {
    const canvas = document.getElementById("storageUtilizationChart");
    if (!canvas) {
      console.warn("Canvas element 'storageUtilizationChart' not found.");
      return;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      console.error("Could not get 2D context for 'storageUtilizationChart'.");
      return;
    }

    // Use the correct data key from state.charts
    const chartData = this.state.charts.warehouse_distribution || [];
    console.log("Storage chart data:", chartData); // Debug log

    const labels = chartData.map((item) =>
      item.current_warehouse_id ? item.current_warehouse_id[1] : "Unknown"
    );
    const data = chartData.map((item) => item.current_warehouse_id_count || 0);

    this.storageUtilizationChart = new Chart(ctx, {
      type: "bar",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Documents",
            data: data,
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
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: false,
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              precision: 0,
              stepSize: 1,
            },
            title: {
              display: true,
              text: "Count",
            },
          },
          x: {
            title: {
              display: true,
              text: "Warehouses",
            },
          },
        },
      },
    });
  }

  initTransferActivityChart() {
    const canvas = document.getElementById("transferActivityChart");
    if (!canvas) {
      console.warn("Canvas element 'transferActivityChart' not found.");
      return;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      console.error("Could not get 2D context for 'transferActivityChart'.");
      return;
    }

    // Use the correct data key from state.charts
    const chartData = this.state.charts.borrowing_trend || [];
    console.log("Transfer chart data:", chartData); // Debug log

    const labels = chartData.map((item) => item.month || "");
    const data = chartData.map((item) => item.count || 0);

    this.transferActivityChart = new Chart(ctx, {
      type: "line",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Borrowings",
            data: data,
            backgroundColor: "rgba(46, 40, 5, 0.2)",
            borderColor: "rgba(46, 40, 5, 1)",
            tension: 0.4,
            fill: true,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: true,
            position: "top",
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              precision: 0,
              stepSize: 1,
            },
            title: {
              display: true,
              text: "Count",
            },
          },
          x: {
            title: {
              display: true,
              text: "Month",
            },
          },
        },
      },
    });
  }

  // --- Helper Functions ---

  getProgressPercentage(used, total) {
    if (!total || total === 0) return 0;
    return Math.round((used / total) * 100);
  }

  formatDate(dateString) {
    if (!dateString) return "";
    const date = new Date(dateString);
    return date.toLocaleDateString();
  }

  getStatusColor(status) {
    const statusColors = {
      available: "success",
      borrowed: "warning",
      overdue: "danger",
      in_progress: "info",
      completed: "success",
      draft: "secondary",
      partially_borrowed: "warning",
      fully_borrowed: "danger",
      partially_returned: "info",
    };
    return statusColors[status] || "secondary";
  }

  // --- Action Methods ---

  async viewWarehouseDocuments() {
    const domain = this.state.selectedWarehouse
      ? [["current_warehouse_id", "=", this.state.selectedWarehouse.id]]
      : [];
    if (this.action) {
      return this.action.doAction({
        name: "Documents",
        type: "ir.actions.act_window",
        res_model: "document.document",
        view_mode: "list,form",
        views: [
          [false, "list"],
          [false, "form"],
        ],
        domain: domain,
        target: "current",
      });
    }
  }

  async viewBorrowedDocuments() {
    const domain = [["state", "in", ["partially_borrowed", "fully_borrowed"]]];
    if (this.state.selectedWarehouse) {
      domain.push([
        "current_warehouse_id",
        "=",
        this.state.selectedWarehouse.id,
      ]);
    }
    if (this.action) {
      return this.action.doAction({
        name: "Borrowed Documents",
        type: "ir.actions.act_window",
        res_model: "document.document",
        view_mode: "list,form",
        views: [
          [false, "list"],
          [false, "form"],
        ],
        domain: domain,
        target: "current",
      });
    }
  }

  async viewIncomingTransfers() {
    const domain = [["state", "in", ["draft", "in_progress"]]]; // Fixed domain
    if (this.state.selectedWarehouse) {
      domain.push(["to_warehouse_id", "=", this.state.selectedWarehouse.id]);
    }
    if (this.action) {
      return this.action.doAction({
        name: "Incoming Transfers",
        type: "ir.actions.act_window",
        res_model: "document.transfer",
        view_mode: "list,form",
        views: [
          [false, "list"],
          [false, "form"],
        ],
        domain: domain,
        target: "current",
      });
    }
  }

  async createDocumentReceiving() {
    if (this.action) {
      return this.action.doAction({
        name: "New Document",
        type: "ir.actions.act_window",
        res_model: "document.document",
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
        context: this.state.selectedWarehouse
          ? { default_current_warehouse_id: this.state.selectedWarehouse.id }
          : {},
      });
    }
  }

  async createInternalTransfer() {
    if (this.action) {
      return this.action.doAction({
        name: "New Transfer",
        type: "ir.actions.act_window",
        res_model: "document.transfer",
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
        context: this.state.selectedWarehouse
          ? { default_from_warehouse_id: this.state.selectedWarehouse.id }
          : {},
      });
    }
  }

  async viewWarehouseReports() {
    if (this.action) {
      return this.action.doAction({
        name: "Warehouse Reports",
        type: "ir.actions.act_window",
        res_model: "document.dashboard",
        view_mode: "pivot,graph",
        views: [
          [false, "pivot"],
          [false, "graph"],
        ],
        target: "current",
      });
    }
  }

  async viewTransfer(transferId) {
    if (this.action && transferId) {
      return this.action.doAction({
        name: "Transfer",
        type: "ir.actions.act_window",
        res_model: "document.transfer",
        res_id: transferId,
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
      });
    }
  }

  async viewBorrowing(borrowingId) {
    if (this.action && borrowingId) {
      return this.action.doAction({
        name: "Borrowing",
        type: "ir.actions.act_window",
        res_model: "document.borrowing",
        res_id: borrowingId,
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
      });
    }
  }
}

// Register the component
registry
  .category("actions")
  .add("document_warehouse_dashboard_manager", WarehouseDashboardManager);
