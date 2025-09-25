from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class DocumentDashboard(models.Model):
    _name = "document.dashboard"
    _description = "Document Management Dashboard"
    _auto = False

    # Dashboard KPI fields
    total_documents = fields.Integer(string="Total Documents")
    available_documents = fields.Integer(string="Available Documents")
    borrowed_documents = fields.Integer(string="Borrowed Documents")
    overdue_documents = fields.Integer(string="Overdue Documents")
    total_invoices = fields.Float(string="Total Invoice Amount")  # Changed to Float
    total_invoices_extension = fields.Float(string="Total Invoice Extension Amount")
    active_transfers = fields.Integer(string="Active Transfers")
    total_borrowers = fields.Integer(string="Total Borrowers")
    documents_in_transfer = fields.Integer(string="Documents in Transfer")
    total_boxes = fields.Integer(string="Total Boxes")  # New field

    @api.model
    def get_dashboard_data(self):
        """Get all dashboard data in one call"""

        # Get document statistics
        documents = self.env["document.document"].search([])
        total_docs = len(documents)
        available_docs = len(documents.filtered(lambda d: d.state == "available"))
        borrowed_docs = len(
            documents.filtered(
                lambda d: d.state in ["partially_borrowed", "fully_borrowed"]
            )
        )
        overdue_docs = len(documents.filtered(lambda d: d.is_overdue))
        transfer_docs = len(documents.filtered(lambda d: d.is_transfer))

        # Get total boxes count
        total_boxes_count = self.env["document.box"].search_count([])

        # Get total invoice amount instead of count
        invoice_total = 0
        unpaid_invoices = self.env["account.move"].search(
            [
                ("move_type", "in", ["out_invoice", "in_invoice"]),
                ("state", "=", "posted"),  # Only posted invoices
                (
                    "payment_state",
                    "in",
                    ["not_paid", "partial"],
                ),  # Only unpaid or partially paid
            ]
        )

        for invoice in unpaid_invoices:
            # Calculate remaining amount to pay
            remaining_amount = invoice.amount_residual

            # For customer invoices (out_invoice), add to total
            # For vendor bills (in_invoice), subtract from total
            if invoice.move_type == "out_invoice":
                invoice_total += remaining_amount
            elif invoice.move_type == "in_invoice":
                invoice_total -= remaining_amount

        invoice_extension_total = 0
        extension_invoices = self.env["account.move.extension"].search(
            [
                ("move_type", "in", ["out_invoice", "in_invoice"]),
                ("state", "=", "posted"),  # Only posted invoices
                (
                    "payment_state",
                    "in",
                    ["not_paid", "partial"],
                ),  # Only unpaid or partially paid
            ]
        )

        for invoice in extension_invoices:
            # Calculate remaining amount to pay
            remaining_amount = invoice.amount_residual

            # For customer invoices (out_invoice), add to total
            # For vendor bills (in_invoice), subtract from total
            if invoice.move_type == "out_invoice":
                invoice_extension_total += remaining_amount
            elif invoice.move_type == "in_invoice":
                invoice_extension_total -= remaining_amount

        # Get active transfers
        active_transfers = self.env["document.transfer"].search_count(
            [("state", "=", "in_progress")]
        )

        # Get borrower count
        borrowers = self.env["document.borrowing"].search(
            [("state", "in", ["borrowed", "partially_returned", "overdue"])]
        )
        total_borrowers = len(borrowers.mapped("customer_id"))

        # Document type distribution
        doc_types = self.env["document.document"].read_group(
            [], ["document_type"], ["document_type"]
        )

        # Warehouse distribution
        warehouse_dist = self.env["document.document"].read_group(
            [("current_warehouse_id", "!=", False)],
            ["current_warehouse_id"],
            ["current_warehouse_id"],
        )

        # Box utilization data
        box_utilization = self._get_box_utilization()

        # Monthly borrowing trend (last 6 months)
        borrowing_trend = self._get_borrowing_trend()

        # Recent activities
        recent_borrowings = self._get_recent_borrowings()
        recent_transfers = self._get_recent_transfers()
        recent_documents = self._get_recent_documents()
        overdue_items = self._get_overdue_items()

        result = {
            "kpis": {
                "total_documents": total_docs,
                "available_documents": available_docs,
                "borrowed_documents": borrowed_docs,
                "overdue_documents": overdue_docs,
                "total_invoices": invoice_total,  # Now contains total amount
                "total_invoices_extension": invoice_extension_total,
                "active_transfers": active_transfers,
                "total_borrowers": total_borrowers,
                "documents_in_transfer": transfer_docs,
                "total_boxes": total_boxes_count,  # Added boxes count
            },
            "charts": {
                "document_types": doc_types,
                "warehouse_distribution": warehouse_dist,
                "borrowing_trend": borrowing_trend,
                "box_utilization": box_utilization,  # Added box utilization chart
            },
            "activities": {
                "recent_borrowings": recent_borrowings,
                "recent_transfers": recent_transfers,
                "recent_documents": recent_documents,
                "overdue_items": overdue_items,
            },
        }

        print(f"DEBUG: Returning KPIs = {result['kpis']}")
        return result

    def _get_box_utilization(self):
        """Get box utilization data for charts"""
        boxes = self.env["document.box"].search([("box_status", "=", "active")])
        
        utilization_data = {
            "underutilized": 0,  # < 30%
            "optimal": 0,        # 30-80%
            "high": 0,          # 80-95%
            "overutilized": 0   # > 95%
        }
        
        for box in boxes:
            utilization = box.utilization_percentage
            if utilization < 30:
                utilization_data["underutilized"] += 1
            elif utilization <= 80:
                utilization_data["optimal"] += 1
            elif utilization <= 95:
                utilization_data["high"] += 1
            else:
                utilization_data["overutilized"] += 1
        
        return [
            {"category": "Under-utilized (<30%)", "count": utilization_data["underutilized"]},
            {"category": "Optimal (30-80%)", "count": utilization_data["optimal"]},
            {"category": "High (80-95%)", "count": utilization_data["high"]},
            {"category": "Over-utilized (>95%)", "count": utilization_data["overutilized"]},
        ]

    def _get_borrowing_trend(self):
        """Get borrowing trend for the last 6 months"""
        query = """
            SELECT
                TO_CHAR(borrow_date, 'YYYY-MM') as month,
                COUNT(*) as count
            FROM document_borrowing
            WHERE borrow_date >= CURRENT_DATE - INTERVAL '6 months'
            GROUP BY TO_CHAR(borrow_date, 'YYYY-MM')
            ORDER BY month
        """
        self.env.cr.execute(query)
        return self.env.cr.dictfetchall()

    def _get_recent_documents(self):
        docs = self.env["document.document"].search(
            [], limit=10, order="create_date desc"
        )
        return [
            {
                "id": doc.id,
                "name": doc.name,
                "customer": doc.customer_id.name if doc.customer_id else "No Customer",
                "created_date": doc.create_date,
                "state": doc.state,
            }
            for doc in docs
        ]

    def _get_recent_borrowings(self):
        """Get recent borrowings (last 10) - FIXED document reference"""
        borrowings = self.env["document.borrowing"].search(
            [("state", "in", ["borrowed", "partially_returned", "overdue"])],
            limit=10,
            order="borrow_date desc",
        )

        result = []
        for borrowing in borrowings:
            # Get first document name from borrowing lines
            document_name = ""
            if borrowing.borrowing_line_ids:
                first_doc = borrowing.borrowing_line_ids[0].document_id
                if first_doc:
                    document_name = first_doc.name
                    if len(borrowing.borrowing_line_ids) > 1:
                        document_name += f" +{len(borrowing.borrowing_line_ids)-1} more"

            result.append(
                {
                    "id": borrowing.id,
                    "name": borrowing.name,
                    "document": document_name,
                    "borrower": borrowing.customer_id.name,
                    "borrow_date": borrowing.borrow_date,
                    "return_date": borrowing.return_date,
                    "state": borrowing.state,
                    "is_overdue": borrowing.is_overdue,
                }
            )
        return result

    def _get_recent_transfers(self):
        """Get recent transfers (last 10)"""
        transfers = self.env["document.transfer"].search(
            [("state", "in", ["in_progress", "completed"])],
            limit=10,
            order="create_date desc",
        )

        return [
            {
                "id": t.id,
                "name": t.name,
                "from_warehouse": t.from_warehouse_id.name,
                "to_warehouse": t.to_warehouse_id.name,
                "transfer_date": t.transfer_date,
                "state": t.state,
                "type": t.transfer_type,
                "total_items": (
                    t.total_documents
                    if t.transfer_type == "document"
                    else t.total_boxes
                ),
            }
            for t in transfers
        ]

    def _get_overdue_items(self):
        """Get overdue borrowings - FIXED document reference"""
        overdue_borrowings = self.env["document.borrowing"].search(
            [("state", "=", "overdue")], limit=10, order="return_date asc"
        )

        result = []
        for borrowing in overdue_borrowings:
            # Get first document name from borrowing lines
            document_name = ""
            if borrowing.borrowing_line_ids:
                first_doc = borrowing.borrowing_line_ids[0].document_id
                if first_doc:
                    document_name = first_doc.name
                    if len(borrowing.borrowing_line_ids) > 1:
                        document_name += f" +{len(borrowing.borrowing_line_ids)-1} more"

            result.append(
                {
                    "id": borrowing.id,
                    "name": borrowing.name,
                    "document": document_name,
                    "borrower": borrowing.customer_id.name,
                    "return_date": borrowing.return_date,
                    "overdue_days": borrowing.overdue_days,
                    "remaining_quantity": borrowing.total_remaining,
                }
            )
        return result

    @api.model
    def get_document_state_data(self):
        """Get document state distribution for pie chart"""
        return self.env["document.document"].read_group([], ["state"], ["state"])

    @api.model
    def get_warehouse_utilization(self):
        """Get warehouse utilization data"""
        warehouses = self.env["document.warehouse"].search([])
        data = []

        for warehouse in warehouses:
            total_docs = self.env["document.document"].search_count(
                [("current_warehouse_id", "=", warehouse.id)]
            )
            borrowed_docs = self.env["document.document"].search_count(
                [
                    ("current_warehouse_id", "=", warehouse.id),
                    ("state", "in", ["partially_borrowed", "fully_borrowed"]),
                ]
            )

            data.append(
                {
                    "warehouse": warehouse.name,
                    "total_documents": total_docs,
                    "borrowed_documents": borrowed_docs,
                    "available_documents": total_docs - borrowed_docs,
                }
            )

        return data

    @api.model
    def get_box_statistics(self):
        """Get detailed box statistics"""
        boxes = self.env["document.box"].search([])
        
        stats = {
            "total_boxes": len(boxes),
            "active_boxes": len(boxes.filtered(lambda b: b.box_status == "active")),
            "archived_boxes": len(boxes.filtered(lambda b: b.box_status == "archived")),
            "full_boxes": len(boxes.filtered(lambda b: b.box_status == "full")),
            "empty_boxes": len(boxes.filtered(lambda b: b.document_count == 0)),
            "average_utilization": sum(boxes.mapped("utilization_percentage")) / len(boxes) if boxes else 0,
            "underutilized_boxes": len(boxes.filtered(lambda b: b.utilization_percentage < 30)),
            "overutilized_boxes": len(boxes.filtered(lambda b: b.utilization_percentage > 95)),
        }
        
        return stats

    @api.model
    def action_view_documents(self, domain=None):
        """Action to view documents with optional domain"""
        action = {
            "name": _("Documents"),
            "type": "ir.actions.act_window",
            "res_model": "document.document",
            "view_mode": "kanban,list,form",
            "target": "current",
        }
        if domain:
            action["domain"] = domain
        return action

    @api.model
    def action_view_borrowings(self, domain=None):
        """Action to view borrowings with optional domain"""
        action = {
            "name": _("Borrowings"),
            "type": "ir.actions.act_window",
            "res_model": "document.borrowing",
            "view_mode": "list,form",
            "target": "current",
        }
        if domain:
            action["domain"] = domain
        return action

    @api.model
    def action_view_transfers(self, domain=None):
        """Action to view transfers with optional domain"""
        action = {
            "name": _("Transfers"),
            "type": "ir.actions.act_window",
            "res_model": "document.transfer",
            "view_mode": "list,form",
            "target": "current",
        }
        if domain:
            action["domain"] = domain
        return action

    @api.model
    def action_view_boxes(self, domain=None):
        """Action to view boxes with optional domain"""
        action = {
            "name": _("Document Boxes"),
            "type": "ir.actions.act_window",
            "res_model": "document.box",
            "view_mode": "kanban,list,form",
            "target": "current",
        }
        if domain:
            action["domain"] = domain
        return action

    @api.model
    def action_new_borrowing(self):
        """Action to create new borrowing"""
        return {
            "name": _("New Borrowing"),
            "type": "ir.actions.act_window",
            "res_model": "document.borrowing",
            "view_mode": "form",
            "target": "new",
        }

    @api.model
    def action_new_transfer(self):
        """Action to create new transfer"""
        return {
            "name": _("New Transfer"),
            "type": "ir.actions.act_window",
            "res_model": "document.transfer",
            "view_mode": "form",
            "target": "current",
        }

    @api.model
    def action_new_box(self):
        """Action to create new box"""
        return {
            "name": _("New Box"),
            "type": "ir.actions.act_window",
            "res_model": "document.box",
            "view_mode": "form",
            "target": "new",
        }
